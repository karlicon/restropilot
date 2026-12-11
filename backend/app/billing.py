"""Sandbox subscription checkout. Provider webhooks reconcile against provider state."""

import asyncio
import hashlib
import hmac
import json
import os
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from .auth import Actor, Db, branch_access
from .insights import PLANS
from .models import BillingEvent, Checkout, Restaurant, Subscription
from .operations import audit

router = APIRouter(prefix="/api")
OWNERS = {"owner", "platform_admin"}
PAID_PLANS = {plan["id"] for plan in PLANS if plan["price"] is not None}
OPEN = {"creating", "pending", "review", "active", "past_due", "paused"}


def price_for(provider, plan):
    return os.getenv(f"{provider.upper()}_{plan.upper()}_PRICE_ID", "").strip()


def channels(plan, demo=False):
    result = ["simulator"] if demo or os.getenv("BILLING_SIMULATOR") == "1" else []
    if demo or plan not in PAID_PLANS:
        return result if plan in PAID_PLANS else []
    if (
        os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_")
        and os.getenv("STRIPE_WEBHOOK_SECRET")
        and price_for("stripe", plan)
    ):
        result.append("stripe")
    if (
        os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_")
        and all(
            os.getenv(name)
            for name in ("RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")
        )
        and price_for("razorpay", plan)
    ):
        result.append("razorpay")
    return result


def account(db, restaurant_id):
    subscription = db.scalar(
        select(Subscription)
        .where(Subscription.restaurant_id == restaurant_id)
        .with_for_update()
    )
    if not subscription:
        raise HTTPException(404, "Subscription not found.")
    return subscription


def serialize(item):
    if not item:
        return None
    return {
        "reference": item.reference,
        "provider": item.provider,
        "plan": item.plan,
        "state": item.state,
        "url": item.url if item.state == "pending" else None,
    }


def current_checkout(db, restaurant_id):
    return db.scalar(
        select(Checkout)
        .where(Checkout.restaurant_id == restaurant_id, Checkout.state.in_(OPEN))
        .order_by(Checkout.id.desc())
        .limit(1)
    )


def provider_call(provider, method, path, **kwargs):
    if provider == "stripe":
        key = os.getenv("STRIPE_SECRET_KEY", "")
        if not key.startswith("sk_test_"):
            raise HTTPException(503, "Configure a Stripe test key.")
        auth, base = (key, ""), "https://api.stripe.com/v1/"
    else:
        key = os.getenv("RAZORPAY_KEY_ID", "")
        if not key.startswith("rzp_test_"):
            raise HTTPException(503, "Configure a Razorpay test key.")
        auth, base = (
            (key, os.environ["RAZORPAY_KEY_SECRET"]),
            "https://api.razorpay.com/v1/",
        )
    return httpx.request(method, base + path, auth=auth, timeout=10, **kwargs)


def validate_price(provider, plan):
    price_id = price_for(provider, plan)
    expected = next(row["price"] for row in PLANS if row["id"] == plan) * 100
    path = ("prices/" if provider == "stripe" else "plans/") + price_id
    try:
        item = provider_call(provider, "GET", path).raise_for_status().json()
        if provider == "stripe":
            matches = (
                item["livemode"] is False
                and item["active"] is True
                and item["currency"].upper() == "INR"
                and item["unit_amount"] == expected
                and item["recurring"]["interval"] == "month"
                and item["recurring"]["interval_count"] == 1
            )
        else:
            matches = (
                item["period"] == "monthly"
                and item["interval"] == 1
                and item["item"]["currency"].upper() == "INR"
                and item["item"]["amount"] == expected
            )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(502, "The provider price could not be verified.") from None
    if not matches:
        raise HTTPException(
            409,
            "The configured provider price must match the displayed monthly INR price.",
        )


def subscription_summary(item, restaurant):
    return {
        "plan": item.plan,
        "status": item.status,
        "checkout_enabled": bool(channels(item.plan, restaurant.demo)),
    }


@router.get("/branches/{branch_id}/subscription")
def subscription(branch_id: int, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS)
    restaurant = db.get(Restaurant, branch.restaurant_id)
    return subscription_summary(account(db, restaurant.id), restaurant)


class PlanChoice(BaseModel):
    plan: Literal["starter", "professional", "premium", "enterprise"]


@router.patch("/branches/{branch_id}/subscription")
def choose_plan(branch_id: int, data: PlanChoice, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS, lock=True)
    restaurant = db.get(Restaurant, branch.restaurant_id)
    item = account(db, restaurant.id)
    if current_checkout(db, restaurant.id):
        raise HTTPException(409, "Complete the existing checkout before changing plans.")
    item.plan = data.plan
    audit(db, branch_id, user.id, "Plan preference updated", data.plan)
    db.commit()
    return subscription_summary(item, restaurant)


class Choice(BaseModel):
    plan: Literal["starter", "professional", "premium"]
    provider: Literal["simulator", "stripe", "razorpay"]


@router.get("/branches/{branch_id}/billing")
def billing(branch_id: int, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS)
    restaurant = db.get(Restaurant, branch.restaurant_id)
    sub = account(db, restaurant.id)
    return {
        "status": sub.status,
        "plan": sub.plan,
        "checkout": serialize(current_checkout(db, restaurant.id)),
        "providers": {
            plan: channels(plan, restaurant.demo) for plan in sorted(PAID_PLANS)
        },
    }


@router.post("/branches/{branch_id}/billing/checkout")
def checkout(branch_id: int, data: Choice, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS, lock=True)
    restaurant = db.get(Restaurant, branch.restaurant_id)
    account(db, restaurant.id)
    if data.provider not in channels(data.plan, restaurant.demo):
        raise HTTPException(422, "This sandbox provider is unavailable for this plan.")
    existing = current_checkout(db, restaurant.id)
    if existing:
        if existing.plan == data.plan and existing.provider == data.provider:
            return serialize(existing)
        raise HTTPException(409, "Finish or cancel the current subscription first.")
    if data.provider != "simulator":
        validate_price(data.provider, data.plan)
    item = Checkout(
        restaurant_id=restaurant.id,
        plan=data.plan,
        provider=data.provider,
        price_id=price_for(data.provider, data.plan) or data.plan,
    )
    db.add(item)
    db.flush()
    audit(db, branch_id, user.id, "Sandbox checkout requested", data.plan)
    if data.provider == "simulator":
        item.state = "pending"
        db.commit()
        return serialize(item)
    # Reserve the attempt before contacting a provider. An ambiguous timeout must
    # never cause another Razorpay subscription to be created by a retry.
    db.commit()
    meta = {"dinepilot_ref": item.reference}
    origin = os.environ.get("PUBLIC_URL", "http://localhost:3000").rstrip("/")
    try:
        if data.provider == "stripe":
            response = provider_call(
                "stripe",
                "POST",
                "checkout/sessions",
                headers={"Idempotency-Key": item.reference},
                data={
                    "mode": "subscription",
                    "line_items[0][price]": item.price_id,
                    "line_items[0][quantity]": "1",
                    "client_reference_id": item.reference,
                    "subscription_data[metadata][dinepilot_ref]": item.reference,
                    "success_url": origin + "/operations",
                    "cancel_url": origin + "/operations",
                },
            )
        else:
            response = provider_call(
                "razorpay",
                "POST",
                "subscriptions",
                json={
                    "plan_id": item.price_id,
                    "total_count": 120,
                    "quantity": 1,
                    "customer_notify": 0,
                    "notes": meta,
                },
            )
        response.raise_for_status()
        value = response.json()
        url = value["url" if data.provider == "stripe" else "short_url"]
        parsed = urlsplit(url)
        hosts = (
            {"checkout.stripe.com"}
            if data.provider == "stripe"
            else {"rzp.io", "rzp.io.in", "razorpay.com"}
        )
        if parsed.scheme != "https" or parsed.hostname not in hosts:
            raise ValueError("Unexpected checkout URL")
        db.refresh(item, with_for_update=True)
        item.url, item.remote_id = url, value["id"]
        if data.provider == "razorpay":
            item.recurring_id = value["id"]
        if item.state == "creating":
            item.state = "pending"
        db.commit()
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        db.refresh(item, with_for_update=True)
        if item.state == "creating":
            definitive = isinstance(
                exc, httpx.HTTPStatusError
            ) and exc.response.status_code in {400, 401, 403, 404, 422}
            item.state = "failed" if definitive else "review"
        db.commit()
        raise HTTPException(
            502,
            "Checkout could not be confirmed. Check billing status before retrying.",
        ) from None
    return serialize(item)


class Decision(BaseModel):
    action: Literal["confirm", "cancel"]


@router.post("/branches/{branch_id}/billing/{reference}/simulate")
def simulate(branch_id: int, reference: str, data: Decision, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS, lock=True)
    sub = account(db, branch.restaurant_id)
    item = current_checkout(db, branch.restaurant_id)
    if not item or item.reference != reference or item.provider != "simulator":
        raise HTTPException(404, "Sandbox checkout not found.")
    if item.state not in {"pending", "active"}:
        raise HTTPException(409, "This checkout is closed.")
    item.state = "active" if data.action == "confirm" else "cancelled"
    sub.status = "sandbox_active" if item.state == "active" else "trial"
    sub.plan, sub.provider, sub.external_id = item.plan, item.provider, item.reference
    audit(db, branch_id, user.id, "Simulated subscription " + item.state, item.plan)
    db.commit()
    return serialize(item)


@router.post("/branches/{branch_id}/billing/{reference}/cancel")
def cancel(branch_id: int, reference: str, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS, lock=True)
    sub = account(db, branch.restaurant_id)
    item = current_checkout(db, branch.restaurant_id)
    if not item or item.reference != reference or item.provider == "simulator":
        raise HTTPException(404, "Hosted checkout not found.")
    try:
        if item.provider == "stripe" and item.recurring_id:
            response = provider_call(
                "stripe", "DELETE", "subscriptions/" + item.recurring_id
            )
            expected = "canceled"
        elif item.provider == "stripe" and item.remote_id:
            response = provider_call(
                "stripe", "POST", "checkout/sessions/" + item.remote_id + "/expire"
            )
            expected = "expired"
        elif item.provider == "razorpay" and item.recurring_id:
            response = provider_call(
                "razorpay",
                "POST",
                "subscriptions/" + item.recurring_id + "/cancel",
                json={"cancel_at_cycle_end": 0},
            )
            expected = "cancelled"
        else:
            raise HTTPException(409, "Provider confirmation is still pending.")
        if response.raise_for_status().json()["status"] != expected:
            raise HTTPException(409, "Awaiting provider confirmation.")
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(
            502, "Cancellation was not confirmed. Refresh the billing status."
        ) from None
    item.state = "expired" if expected == "expired" else "cancelled"
    if sub.provider == item.provider and sub.external_id == item.recurring_id:
        sub.status = "sandbox_cancelled"
    audit(db, branch_id, user.id, "Sandbox checkout cancelled", item.plan)
    db.commit()
    return serialize(item)


def verified_event(provider, raw, headers):
    secret = os.getenv(provider.upper() + "_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, "Webhook is unconfigured.")
    key = secret.encode()
    if provider == "stripe":
        pairs = [
            part.strip().partition("=")
            for part in headers.get("stripe-signature", "").split(",")
        ]
        stamp = next((v for k, _, v in pairs if k == "t"), "")
        if (
            not stamp.isdigit()
            or len(stamp) > 12
            or abs(time.time() - int(stamp)) > 300
        ):
            raise HTTPException(400, "Invalid webhook timestamp.")
        expected = hmac.new(
            key, stamp.encode() + b"." + raw, hashlib.sha256
        ).hexdigest()
        valid = any(hmac.compare_digest(expected, v) for k, _, v in pairs if k == "v1")
    else:
        expected = hmac.new(key, raw, hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(expected, headers.get("x-razorpay-signature", ""))
    if not valid:
        raise HTTPException(400, "Invalid webhook signature.")
    try:
        event = json.loads(raw)
        if not isinstance(event, dict):
            raise ValueError()
        return event
    except ValueError:
        raise HTTPException(400, "Invalid event.") from None


@router.post("/billing/webhooks/{provider}")
async def webhook(provider: Literal["stripe", "razorpay"], request: Request, db: Db):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 1024 * 1024:
            raise HTTPException(413, "Event too large.")
    event = verified_event(provider, bytes(raw), request.headers)
    return await asyncio.to_thread(
        reconcile, provider, event, request.headers, bytes(raw), db
    )


def reconcile(provider, event, headers, raw, db):
    # Providers send unrelated event types to shared endpoints. Only known local
    # checkout references are actionable. Re-read canonical state for late events.
    if provider == "stripe":
        if event.get("livemode") is not False:
            raise HTTPException(400, "A Stripe test event is required.")
        kind = event.get("type", "")
        obj = event.get("data", {}).get("object", {})
        if kind.startswith("customer.subscription."):
            ref = obj.get("metadata", {}).get("dinepilot_ref")
            remote = obj.get("id")
        elif kind in {"checkout.session.completed", "checkout.session.expired"}:
            ref = obj.get("client_reference_id")
            remote = obj.get("subscription")
        else:
            return {"received": True}
        event_id = event.get("id")
    else:
        if not event.get("event", "").startswith("subscription."):
            return {"received": True}
        kind = event["event"]
        obj = event.get("payload", {}).get("subscription", {}).get("entity", {})
        ref = obj.get("notes", {}).get("dinepilot_ref")
        remote = obj.get("id")
        event_id = (
            headers.get("x-razorpay-event-id")
            or hashlib.sha256(raw).hexdigest()
        )
    item = db.scalar(
        select(Checkout)
        .where(Checkout.reference == ref, Checkout.provider == provider)
        .with_for_update()
    )
    if not item:
        return {"received": True}
    if not event_id or not isinstance(event_id, str) or len(event_id) > 255:
        raise HTTPException(400, "Invalid event identifier.")
    if db.scalar(
        select(BillingEvent.id).where(
            BillingEvent.provider == provider, BillingEvent.event_id == event_id
        )
    ):
        return {"received": True}
    sub = account(db, item.restaurant_id)
    if kind == "checkout.session.expired":
        if item.state in {"creating", "pending", "review"} and item.remote_id in {
            None,
            obj.get("id"),
        }:
            item.state = "expired"
    else:
        if (
            not isinstance(remote, str)
            or not remote.startswith("sub_")
            or not remote[4:].isalnum()
            or item.recurring_id not in {None, remote}
        ):
            raise HTTPException(400, "Invalid subscription reference.")
        try:
            result = (
                provider_call(provider, "GET", "subscriptions/" + remote)
                .raise_for_status()
                .json()
            )
            if provider == "stripe":
                valid = (
                    result.get("livemode") is False
                    and result["metadata"].get("dinepilot_ref") == ref
                    and any(
                        line["price"]["id"] == item.price_id
                        for line in result["items"]["data"]
                    )
                )
            else:
                valid = (
                    result["notes"].get("dinepilot_ref") == ref
                    and result["plan_id"] == item.price_id
                )
            if not valid or result.get("id") != remote:
                raise HTTPException(400, "Subscription does not match checkout.")
            states = {
                "active": "active",
                "trialing": "active",
                "cancelled": "cancelled",
                "canceled": "cancelled",
                "completed": "cancelled",
                "expired": "expired",
                "incomplete_expired": "expired",
                "halted": "past_due",
                "past_due": "past_due",
                "unpaid": "past_due",
                "paused": "paused",
                "incomplete": "pending",
                "created": "pending",
                "authenticated": "pending",
                "pending": "pending",
            }
            state = states[result["status"]]
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            raise HTTPException(
                502, "Unable to reconcile provider subscription."
            ) from None
        item.state, item.recurring_id = state, remote
        latest = db.scalar(
            select(Checkout.id)
            .where(Checkout.restaurant_id == item.restaurant_id)
            .order_by(Checkout.id.desc())
            .limit(1)
        )
        if latest == item.id:
            sub.status, sub.provider, sub.external_id, sub.plan = (
                "sandbox_" + state,
                provider,
                remote,
                item.plan,
            )
    db.add(BillingEvent(provider=provider, event_id=event_id, checkout_id=item.id))
    db.commit()
    return {"received": True}
