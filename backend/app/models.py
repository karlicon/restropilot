from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column as col

from .db import Base, now


class Record:
    id: Mapped[int] = col(primary_key=True)


class Created:
    created_at: Mapped[datetime] = col(default=now)


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = col(String(254), unique=True)
    name: Mapped[str]
    password: Mapped[str]
    demo: Mapped[bool] = col(default=False)
    platform_admin: Mapped[bool] = col(default=False)


class Restaurant(Record, Base):
    __tablename__ = "restaurants"
    name: Mapped[str]
    demo: Mapped[bool] = col(default=False)
    retention_days: Mapped[int] = col(default=90)
    average_spend: Mapped[int] = col(default=0)


class Branch(Record, Base):
    __tablename__ = "branches"
    restaurant_id: Mapped[int] = col(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    queue_key: Mapped[str] = col(unique=True, default=lambda: uuid4().hex)
    service_minutes: Mapped[int] = col(default=5)
    queue_minutes: Mapped[int] = col(default=20)
    default_dining_minutes: Mapped[int] = col(default=45)
    timezone: Mapped[str] = col(default="UTC")


class Staff(Record, Base):
    __tablename__ = "staff"
    __table_args__ = (UniqueConstraint("user_id", "restaurant_id", "branch_id"),)
    user_id: Mapped[int] = col(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[int] = col(ForeignKey("restaurants.id"), index=True)
    branch_id: Mapped[int | None] = col(ForeignKey("branches.id"))
    role: Mapped[str]
    section: Mapped[str] = col(default="")


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    digest: Mapped[str] = col(primary_key=True)
    user_id: Mapped[int] = col(ForeignKey("users.id"), index=True)
    purpose: Mapped[str]
    expires_at: Mapped[datetime]


class AtBranch:
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)


class Table(Record, AtBranch, Base):
    __tablename__ = "tables"
    __table_args__ = (UniqueConstraint("branch_id", "label"),)
    label: Mapped[str]
    capacity: Mapped[int]
    status: Mapped[str] = col(default="available")
    x: Mapped[float]
    y: Mapped[float]
    w: Mapped[float] = col(default=12)
    h: Mapped[float] = col(default=19)
    section: Mapped[str] = col(default="Main dining")
    combine_group: Mapped[str | None]
    waiter_id: Mapped[int | None] = col(ForeignKey("staff.id"))
    last_service_at: Mapped[datetime | None]
    manual_until: Mapped[datetime | None]


class Occupancy(Record, AtBranch, Base):
    __tablename__ = "occupancy_sessions"
    table_id: Mapped[int] = col(ForeignKey("tables.id"), index=True)
    party: Mapped[int | None]
    source: Mapped[str]
    started_at: Mapped[datetime] = col(default=now)
    ended_at: Mapped[datetime | None]
    cleaned_at: Mapped[datetime | None]


class Waiting(Record, AtBranch, Created, Base):
    __tablename__ = "waiting_lists"
    ticket: Mapped[str] = col(unique=True, default=lambda: uuid4().hex)
    name: Mapped[str]
    party: Mapped[int]
    notification_channel: Mapped[str | None]
    phone_encrypted: Mapped[str | None]
    status: Mapped[str] = col(default="waiting")
    updated_at: Mapped[datetime | None]


class Task(Record, AtBranch, Created, Base):
    __tablename__ = "tasks"
    title: Mapped[str]
    kind: Mapped[str] = col(default="general")
    table_id: Mapped[int | None] = col(ForeignKey("tables.id"))
    assignee_id: Mapped[int | None] = col(ForeignKey("staff.id"))
    status: Mapped[str] = col(default="open")
    due_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]


class Alert(Record, AtBranch, Created, Base):
    __tablename__ = "alerts"
    key: Mapped[str]
    title: Mapped[str]
    detail: Mapped[str]
    priority: Mapped[str]
    status: Mapped[str] = col(default="open")
    condition_active: Mapped[bool] = col(default=True)
    resolved_at: Mapped[datetime | None]


class Reservation(Record, AtBranch, Base):
    __tablename__ = "reservations"
    table_id: Mapped[int] = col(ForeignKey("tables.id"))
    name: Mapped[str]
    party: Mapped[int]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    status: Mapped[str] = col(default="booked")


class Order(Record, AtBranch, Base):
    __tablename__ = "orders"
    occupancy_id: Mapped[int | None] = col(ForeignKey("occupancy_sessions.id"))
    amount_minor: Mapped[int]
    paid_at: Mapped[datetime]


class Report(Record, AtBranch, Created, Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("branch_id", "period", "starts_at"),)
    period: Mapped[str]
    starts_at: Mapped[datetime]
    values: Mapped[dict] = col(JSON)


class Camera(Record, AtBranch, Base):
    __tablename__ = "cameras"
    name: Mapped[str]
    agent_digest: Mapped[str]
    active: Mapped[bool] = col(default=False)
    confidence: Mapped[float] = col(default=0.55)
    enter_seconds: Mapped[int] = col(default=8)
    exit_seconds: Mapped[int] = col(default=90)
    last_seen_at: Mapped[datetime | None]


class Region(Record, Base):
    __tablename__ = "camera_regions"
    __table_args__ = (UniqueConstraint("camera_id", "table_id"),)
    camera_id: Mapped[int] = col(ForeignKey("cameras.id"), index=True)
    table_id: Mapped[int] = col(ForeignKey("tables.id"))
    polygon: Mapped[list] = col(JSON)
    present: Mapped[bool | None]
    changed_at: Mapped[datetime | None]
    observed_at: Mapped[datetime | None]


class Subscription(Record, Base):
    __tablename__ = "subscriptions"
    restaurant_id: Mapped[int] = col(ForeignKey("restaurants.id"), unique=True)
    plan: Mapped[str] = col(default="starter")
    status: Mapped[str] = col(default="trial")
    provider: Mapped[str | None]
    external_id: Mapped[str | None]


class Audit(Record, AtBranch, Created, Base):
    __tablename__ = "audit_logs"
    user_id: Mapped[int | None] = col(ForeignKey("users.id"))
    action: Mapped[str]
    detail: Mapped[str]


class DemoRequest(Record, Created, Base):
    __tablename__ = "demo_requests"
    email: Mapped[str]
    restaurant: Mapped[str]


class Checkout(Record, Created, Base):
    __tablename__ = "checkouts"
    reference: Mapped[str] = col(unique=True, default=lambda: uuid4().hex)
    restaurant_id: Mapped[int] = col(ForeignKey("restaurants.id"), index=True)
    plan: Mapped[str]
    price_id: Mapped[str]
    provider: Mapped[str]
    state: Mapped[str] = col(default="creating")
    url: Mapped[str | None]
    remote_id: Mapped[str | None]
    recurring_id: Mapped[str | None]


class BillingEvent(Record, Created, Base):
    __tablename__ = "billing_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"),)
    provider: Mapped[str]
    event_id: Mapped[str]
    checkout_id: Mapped[int] = col(ForeignKey("checkouts.id"))


class DeliveryPreferences(AtBranch, Base):
    __tablename__ = "delivery_preferences"
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), primary_key=True)
    owner_id: Mapped[int] = col(ForeignKey("users.id"))
    email_reports: Mapped[bool] = col(default=False)
    whatsapp_encrypted: Mapped[str | None]
    daily: Mapped[bool] = col(default=True)
    weekly: Mapped[bool] = col(default=True)
    enabled_at: Mapped[datetime] = col(default=now)


class Delivery(Record, Created, AtBranch, Base):
    __tablename__ = "deliveries"
    __table_args__ = (UniqueConstraint("branch_id", "event_key", "channel"),)
    transport: Mapped[str]
    event_key: Mapped[str]
    channel: Mapped[str]
    report_id: Mapped[int | None] = col(ForeignKey("reports.id"))
    waiting_id: Mapped[int | None] = col(ForeignKey("waiting_lists.id"))
    status: Mapped[str] = col(default="pending")
    attempts: Mapped[int] = col(default=0)
    next_attempt: Mapped[datetime] = col(default=now)
    provider_id: Mapped[str | None]
