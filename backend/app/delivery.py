"""Branch-scoped delivery consent, transactional outbox and observable dispatch."""

import os
import re
from datetime import timedelta

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from . import integrations
from .auth import Actor, Db, branch_access, lock_branch
from .db import Session, now
from .models import (
    Branch,
    Delivery,
    DeliveryPreferences,
    Report,
    Restaurant,
    User,
    Waiting,
)
from .operations import audit

router = APIRouter(prefix="/api")
OWNERS = {"owner", "platform_admin"}


def phone_cipher():
    key = os.getenv("PII_ENCRYPTION_KEY")
    if not key:
        raise HTTPException(503, "Configure an encryption key to store phone numbers.")
    return Fernet(key)


def normalize_phone(value):
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", value.strip()):
        raise HTTPException(
            422, "Enter an international phone number with its country code."
        )
    return value.strip()


def enqueue(db, branch, channel, *, report=None, waiting=None):
    key = f"report:{report.id}" if report else f"ready:{waiting.id}"
    exists = db.scalar(
        select(Delivery.id).where(
            Delivery.branch_id == branch.id,
            Delivery.event_key == key,
            Delivery.channel == channel,
        )
    )
    if exists is None:
        db.add(
            Delivery(
                branch_id=branch.id,
                event_key=key,
                channel=channel,
                transport=integrations.delivery_mode(),
                report_id=report.id if report else None,
                waiting_id=waiting.id if waiting else None,
            )
        )


def enqueue_report(db, branch, report, period_end):
    prefs = db.get(DeliveryPreferences, branch.id)
    if (
        not prefs
        or prefs.enabled_at > period_end
        or not getattr(prefs, "daily" if report.period == "day" else "weekly")
    ):
        return
    if prefs.email_reports:
        enqueue(db, branch, "email", report=report)
    if prefs.whatsapp_encrypted:
        enqueue(db, branch, "whatsapp", report=report)


class Preferences(BaseModel):
    daily: bool
    weekly: bool
    email_reports: bool
    whatsapp: bool = False
    phone: str | None = Field(default=None, max_length=32)
    phone_consent: bool = False


def prefs_view(db, branch):
    prefs = db.get(DeliveryPreferences, branch.id)
    jobs = list(
        db.scalars(
            select(Delivery)
            .where(Delivery.branch_id == branch.id)
            .order_by(Delivery.id.desc())
            .limit(20)
        )
    )
    return {
        "daily": prefs.daily if prefs else True,
        "weekly": prefs.weekly if prefs else True,
        "email_reports": bool(prefs and prefs.email_reports),
        "whatsapp": bool(prefs and prefs.whatsapp_encrypted),
        "mode": integrations.delivery_mode(),
        "phone_enabled": bool(os.getenv("PII_ENCRYPTION_KEY")),
        "email_available": integrations.available("email", "report"),
        "whatsapp_available": integrations.available("whatsapp", "report"),
        "history": [
            {
                "id": j.id,
                "event": "Management report" if j.report_id else "Table ready",
                "channel": j.channel,
                "status": j.status,
                "attempts": j.attempts,
                "created_at": j.created_at.isoformat() + "Z",
            }
            for j in jobs
        ],
    }


@router.get("/branches/{branch_id}/delivery")
def preferences(branch_id: int, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS)
    return prefs_view(db, branch)


@router.put("/branches/{branch_id}/delivery")
def configure(branch_id: int, data: Preferences, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, OWNERS, lock=True)
    if db.get(Restaurant, branch.restaurant_id).demo:
        raise HTTPException(403, "Connect notifications in an onboarded restaurant.")
    prefs = db.get(DeliveryPreferences, branch.id)
    if prefs is None:
        prefs = DeliveryPreferences(branch_id=branch.id, owner_id=user.id)
        db.add(prefs)
    if data.email_reports and not integrations.available("email", "report"):
        raise HTTPException(422, "Configure SMTP for email delivery.")
    if data.whatsapp:
        if not integrations.available("whatsapp", "report"):
            raise HTTPException(422, "Configure the WhatsApp report template.")
        if data.phone:
            if not data.phone_consent:
                raise HTTPException(
                    422, "Consent is required to send reports to this number."
                )
            prefs.whatsapp_encrypted = (
                phone_cipher().encrypt(normalize_phone(data.phone).encode()).decode()
            )
        elif not prefs.whatsapp_encrypted or prefs.owner_id != user.id:
            raise HTTPException(422, "Provide your WhatsApp number and consent.")
    else:
        prefs.whatsapp_encrypted = None
    prefs.owner_id, prefs.email_reports, prefs.daily, prefs.weekly = (
        user.id,
        data.email_reports,
        data.daily,
        data.weekly,
    )
    prefs.enabled_at = now()
    db.execute(
        update(Delivery)
        .where(
            Delivery.branch_id == branch.id,
            Delivery.report_id.is_not(None),
            Delivery.status == "pending",
        )
        .values(status="cancelled")
    )
    audit(db, branch.id, user.id, "Report delivery preferences updated")
    db.commit()
    return prefs_view(db, branch)


def payload(db, job):
    branch = db.get(Branch, job.branch_id)
    if not branch or db.get(Restaurant, branch.restaurant_id).demo:
        return None
    if job.waiting_id:
        guest = db.get(Waiting, job.waiting_id)
        if (
            not guest
            or guest.status != "ready"
            or guest.notification_channel != job.channel
            or not guest.phone_encrypted
        ):
            return None
        recipient = phone_cipher().decrypt(guest.phone_encrypted.encode()).decode()
        return (
            recipient,
            "Your table is ready",
            f"Your table at {branch.name} is ready. Please check in at reception.",
            "ready",
            [branch.name],
        )
    report = db.get(Report, job.report_id)
    prefs = db.get(DeliveryPreferences, branch.id)
    if (
        not prefs
        or not report
        or not getattr(prefs, "daily" if report.period == "day" else "weekly")
    ):
        return None
    owner = db.get(User, prefs.owner_id)
    try:
        branch_access(db, owner, branch.id, OWNERS)
    except HTTPException:
        return None
    if job.channel == "email" and prefs.email_reports:
        recipient = owner.email
    elif job.channel == "whatsapp" and prefs.whatsapp_encrypted:
        recipient = phone_cipher().decrypt(prefs.whatsapp_encrypted.encode()).decode()
    else:
        return None
    values = report.values
    title = f"{branch.name} · {'Daily' if report.period == 'day' else 'Weekly'} management report"
    guests = values.get("customers", 0)
    summary = (
        f"Recorded guests: {guests}. Seating starts: {values.get('sessions', 0)}. "
        f"Tasks completed: {values.get('completed_tasks', 0)}. Peak seating hour: {values.get('peak') or 'unavailable'}."
    )
    occupied_hours = sum(
        row.get("occupied_hours", 0) for row in values.get("hourly", [])
    )
    waiting = values.get("wait")
    opportunity = values.get("opportunity")
    summary += f" Occupied table-hours: {occupied_hours:.1f}. Service-attention alerts: {values.get('service_alerts', 0)}."
    summary += (
        f" Average wait: {waiting} minutes."
        if waiting is not None
        else " Average wait unavailable."
    )
    summary += (
        f" Estimated sales opportunity: INR {opportunity / 100:,.2f}."
        if opportunity is not None
        else " Sales opportunity unavailable."
    )
    body = title + "\n" + summary + "\n" + " ".join(values.get("recommendations", []))
    return (
        recipient,
        title,
        body,
        "report",
        [
            branch.name,
            report.period,
            summary + " " + " ".join(values.get("recommendations", [])),
        ],
    )


def dispatch_one(job_id):
    # Commit the claim before I/O. A crash or an ambiguous transport failure is
    # marked uncertain and left for provider reconciliation instead of re-sending.
    with Session() as db:
        seed = db.get(Delivery, job_id)
        if not seed:
            return
        lock_branch(db, seed.branch_id)
        db.refresh(seed)
        if seed.status != "pending" or seed.next_attempt > now():
            return
        try:
            message = payload(db, seed)
        except (ValueError, HTTPException, InvalidToken):
            seed.status = "configuration_error"
            db.commit()
            return
        if not message:
            seed.status = "cancelled"
            db.commit()
            return
        if seed.transport == "preview" or integrations.delivery_mode() != "live":
            seed.status = "previewed"
            db.commit()
            return
        channel = seed.channel
        if not integrations.available(channel, message[3]):
            seed.status = "configuration_error"
            db.commit()
            return
        seed.status = "sending"
        seed.attempts += 1
        seed.next_attempt = now() + timedelta(minutes=5)
        db.commit()
    provider_id = None
    try:
        provider_id = integrations.send(channel, *message)
        state = "accepted"
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        state = (
            "retry" if code == 429 else "failed" if 400 <= code < 500 else "uncertain"
        )
    except (httpx.ConnectTimeout, httpx.ConnectError):
        state = "retry"
    except Exception:
        state = "uncertain"
    with Session() as db:
        item = db.get(Delivery, job_id)
        if item.status != "sending":
            return
        item.status = (
            "pending"
            if state == "retry" and item.attempts < 5
            else "failed"
            if state == "retry"
            else state
        )
        item.provider_id = provider_id
        item.next_attempt = now() + timedelta(seconds=30 * 2**item.attempts)
        db.commit()


def drain():
    with Session() as db:
        db.execute(
            update(Delivery)
            .where(Delivery.status == "sending", Delivery.next_attempt <= now())
            .values(status="uncertain")
        )
        ids = list(
            db.scalars(
                select(Delivery.id)
                .where(Delivery.status == "pending", Delivery.next_attempt <= now())
                .order_by(Delivery.id)
                .limit(100)
            )
        )
        db.commit()
    for job_id in ids:
        dispatch_one(job_id)
