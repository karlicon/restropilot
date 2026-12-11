import hashlib
import hmac
import json
import time
from datetime import timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app import billing, integrations
from app.db import Session, now
from app.delivery import drain
from app.models import BillingEvent, Delivery, DeliveryPreferences, Waiting
from app.worker import tick
from test_operations import make_table, onboard


def response(body, status=200):
    return httpx.Response(
        status, json=body, request=httpx.Request("POST", "https://example.test")
    )


@pytest.mark.parametrize("provider", ["stripe", "razorpay"])
def test_checkout_confirmed_by_signed_event_and_canonical_state(
    client, monkeypatch, provider
):
    _, base = onboard(client)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_fixture")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test")
    monkeypatch.setenv(provider.upper() + "_STARTER_PRICE_ID", "monthly_plan")
    monkeypatch.setenv(provider.upper() + "_WEBHOOK_SECRET", "fixture_secret")
    calls = []

    def call(name, method, path, **kwargs):
        calls.append((method, path))
        assert name == provider
        if path in {"prices/monthly_plan", "plans/monthly_plan"}:
            return response(
                {
                    "livemode": False,
                    "active": True,
                    "currency": "inr",
                    "unit_amount": 149900,
                    "recurring": {"interval": "month", "interval_count": 1},
                    "period": "monthly",
                    "interval": 1,
                    "item": {"currency": "INR", "amount": 149900},
                }
            )
        if method == "POST":
            if provider == "stripe":
                assert kwargs["data"]["mode"] == "subscription"
                return response(
                    {
                        "url": "https://checkout.stripe.com/c/pay/test",
                        "id": "cs_test_demo",
                    }
                )
            return response({"short_url": "https://rzp.io/test", "id": "sub_test"})
        return response(
            {
                "id": "sub_test",
                "livemode": False,
                "status": "active",
                "notes": {"dinepilot_ref": ref},
                "plan_id": "monthly_plan",
                "metadata": {"dinepilot_ref": ref},
                "items": {"data": [{"price": {"id": "monthly_plan"}}]},
            }
        )

    monkeypatch.setattr(billing, "provider_call", call)
    assert client.get(base + "/subscription").json()["checkout_enabled"] is True
    payload = {"provider": provider, "plan": "starter"}
    first = client.post(base + "/billing/checkout", json=payload)
    assert first.status_code == 200, first.text
    ref = first.json()["reference"]
    assert (
        client.post(base + "/billing/checkout", json=payload).json()["reference"] == ref
    )
    event = (
        {
            "id": "evt_test",
            "type": "customer.subscription.updated",
            "livemode": False,
            "data": {"object": {"id": "sub_test", "metadata": {"dinepilot_ref": ref}}},
        }
        if provider == "stripe"
        else {
            "event": "subscription.activated",
            "payload": {
                "subscription": {
                    "entity": {"id": "sub_test", "notes": {"dinepilot_ref": ref}}
                }
            },
        }
    )
    raw = json.dumps(event).encode()
    stamp = str(int(time.time()))
    if provider == "stripe":
        mac = hmac.new(
            b"fixture_secret", stamp.encode() + b"." + raw, hashlib.sha256
        ).hexdigest()
        headers = {"stripe-signature": f"t={stamp},v1={mac}"}
    else:
        headers = {
            "x-razorpay-event-id": "evt_test",
            "x-razorpay-signature": hmac.new(
                b"fixture_secret", raw, hashlib.sha256
            ).hexdigest(),
        }
    endpoint = "/api/billing/webhooks/" + provider
    assert client.post(endpoint, content=raw).status_code == 400
    for _ in range(2):
        received = client.post(endpoint, content=raw, headers=headers)
        assert received.is_success, received.text
    assert len(calls) == 3
    assert client.get(base + "/billing").json()["status"] == "sandbox_active"
    assert (
        client.patch(base + "/subscription", json={"plan": "premium"}).status_code
        == 409
    )
    with Session() as db:
        assert len(db.scalars(select(BillingEvent)).all()) == 1


def test_checkout_timeout_not_double_created(client, monkeypatch):
    _, base = onboard(client)
    for key, value in {
        "RAZORPAY_KEY_ID": "rzp_test_abc",
        "RAZORPAY_KEY_SECRET": "secret",
        "RAZORPAY_WEBHOOK_SECRET": "hook",
        "RAZORPAY_STARTER_PRICE_ID": "plan_123",
    }.items():
        monkeypatch.setenv(key, value)
    calls = []

    def timeout(provider, method, path, **kwargs):
        if method == "GET":
            return response(
                {
                    "period": "monthly",
                    "interval": 1,
                    "item": {"currency": "INR", "amount": 149900},
                }
            )
        calls.append(1)
        raise httpx.ReadTimeout("fixture")

    monkeypatch.setattr(billing, "provider_call", timeout)
    path = base + "/billing/checkout"
    choice = {"plan": "starter", "provider": "razorpay"}
    assert client.post(path, json=choice).status_code == 502
    assert client.post(path, json=choice).json()["state"] == "review"
    assert calls == [1]


def test_live_ready_opt_in_and_cancellation(client, monkeypatch):
    monkeypatch.setenv("PII_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DELIVERY_MODE", "live")
    for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"):
        monkeypatch.setenv(key, "fixture")
    _, base = onboard(client)
    make_table(client, base)
    queue = client.get(base + "/snapshot").json()["branch"]["queue_key"]
    guest = {
        "party": 2,
        "name": "Pat",
        "phone": "+14155550100",
        "notification_channel": "sms",
        "consent": False,
    }
    assert client.post("/api/guest/" + queue, json=guest).status_code == 422
    guest["consent"] = True
    sent = []

    def post(url, **kwargs):
        assert url.startswith("https://api.twilio.com/2010-04-01/Accounts/")
        sent.append(kwargs["data"]["To"])
        return response({"sid": "SM_test"})

    monkeypatch.setattr(integrations.httpx, "post", post)
    for cancelled in [True, False]:
        ticket = client.post("/api/guest/" + queue, json=guest).json()["ticket"]
        entry = client.get(base + "/snapshot").json()["queue"][0]
        assert "phone_encrypted" not in entry
        for _ in range(2):
            assert client.patch(
                base + "/queue/" + str(entry["id"]), json={"status": "ready"}
            ).is_success
        if cancelled:
            client.delete("/api/guest/" + queue + "/" + ticket)
        drain()
        drain()
    assert sent == ["+14155550100"]
    with Session() as db:
        assert [
            job.status for job in db.scalars(select(Delivery).order_by(Delivery.id))
        ] == ["cancelled", "accepted"]
        assert (
            db.scalar(select(Waiting).where(Waiting.status == "ready")).phone_encrypted
            != "+14155550100"
        )


def test_daily_weekly_delivery_is_deduplicated(client, monkeypatch):
    monkeypatch.setenv("DELIVERY_MODE", "live")
    monkeypatch.setenv("PII_ENCRYPTION_KEY", Fernet.generate_key().decode())
    for key in (
        "SMTP_HOST",
        "SMTP_FROM",
        "META_ACCESS_TOKEN",
        "META_PHONE_NUMBER_ID",
        "META_API_VERSION",
        "WHATSAPP_REPORT_TEMPLATE",
    ):
        monkeypatch.setenv(key, "fixture")
    email, base = onboard(client)
    prefs = {
        "daily": True,
        "weekly": True,
        "email_reports": True,
        "whatsapp": True,
        "phone": "+14155550101",
        "phone_consent": True,
    }
    assert client.put(base + "/delivery", json=prefs).is_success
    with Session() as db:
        db.scalar(select(DeliveryPreferences)).enabled_at = now() - timedelta(days=10)
        db.commit()
    sent = []

    def send(channel, recipient, *args):
        sent.append((channel, recipient))
        return "fixture"

    monkeypatch.setattr(integrations, "send", send)
    tick()
    tick()
    assert sent.count(("email", email)) == 2
    assert sent.count(("whatsapp", "+14155550101")) == 2
    jobs = client.get(base + "/delivery").json()["history"]
    assert len(jobs) == 4 and all(job["status"] == "accepted" for job in jobs)


def test_whatsapp_official_template_transport(monkeypatch):
    for key, value in {
        "META_PHONE_NUMBER_ID": "12345",
        "META_ACCESS_TOKEN": "test",
        "META_API_VERSION": "v25.0",
        "WHATSAPP_READY_TEMPLATE": "table_ready",
    }.items():
        monkeypatch.setenv(key, value)

    def post(url, **kwargs):
        assert url == "https://graph.facebook.com/v25.0/12345/messages"
        assert kwargs["headers"]["Authorization"] == "Bearer test"
        template = kwargs["json"]["template"]
        assert template["name"] == "table_ready"
        assert template["components"][0]["parameters"][0]["text"] == "Main"
        return response({"messages": [{"id": "wamid.test"}]})

    monkeypatch.setattr(integrations.httpx, "post", post)
    assert (
        integrations.send(
            "whatsapp", "+14155550102", "Ready", "Body", "ready", ["Main"]
        )
        == "wamid.test"
    )


@pytest.mark.parametrize(
    "outcome,expected",
    [
        ("rate_limited", "pending"),
        ("invalid_recipient", "failed"),
        ("timeout", "uncertain"),
    ],
)
def test_delivery_failures_have_distinct_retry_semantics(
    client, monkeypatch, outcome, expected
):
    monkeypatch.setenv("PII_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DELIVERY_MODE", "live")
    for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"):
        monkeypatch.setenv(key, "fixture")
    _, base = onboard(client)
    make_table(client, base)
    guest = {
        "name": "Test guest",
        "party": 2,
        "phone": "+14155550100",
        "consent": True,
        "notification_channel": "sms",
    }
    assert client.post(base + "/queue", json=guest).is_success
    guest_id = client.get(base + "/snapshot").json()["queue"][0]["id"]
    assert client.patch(
        base + f"/queue/{guest_id}", json={"status": "ready"}
    ).is_success

    def fail(*args, **kwargs):
        if outcome == "timeout":
            raise httpx.ReadTimeout("Fixture")
        return response(
            {}, 429 if outcome == "rate_limited" else 400
        ).raise_for_status()

    monkeypatch.setattr(integrations, "send", fail)
    drain()
    drain()
    with Session() as db:
        job = db.scalar(select(Delivery))
        assert (job.status, job.attempts) == (expected, 1)
