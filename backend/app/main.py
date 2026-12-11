import asyncio
import os
import secrets
import smtplib
import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet
from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from . import schemas, integrations
from .delivery import enqueue, normalize_phone
from .auth import (
    Actor,
    COOKIE,
    Db,
    FRONT_DESK,
    MANAGERS,
    PASSWORDS,
    branch_access,
    check_password,
    digest,
    lock_branch,
    login_cookie,
    lookup_user,
    memberships,
    request_secure,
    token,
)
from .db import Session, now
from .demo import seed_demo
from .models import (
    Alert,
    Audit,
    AuthToken,
    Branch,
    Camera,
    DemoRequest,
    Occupancy,
    Order,
    Region,
    Reservation,
    Restaurant,
    Staff,
    Subscription,
    Table,
    Task,
    User,
    Waiting,
)
from .operations import (
    audit,
    elapsed,
    find,
    recommendations,
    refresh_alerts,
    rows,
    transition,
)

from .lifecycle import lifespan

app = FastAPI(title="DinePilot AI", lifespan=lifespan)
RATE = defaultdict(deque)
RATE_LOCK = threading.Lock()


def limit(request, group, maximum=10, seconds=60):
    key = (group, request.client.host if request.client else "unknown")
    timestamp = monotonic()
    with RATE_LOCK:
        if len(RATE) > 4096:
            for candidate in list(RATE):
                if not RATE[candidate] or RATE[candidate][-1] < timestamp - 3600:
                    RATE.pop(candidate)
        attempts = RATE[key]
        while attempts and attempts[0] < timestamp - seconds:
            attempts.popleft()
        if len(attempts) >= maximum:
            raise HTTPException(429, "Too many requests. Try again shortly.")
        attempts.append(timestamp)


def allowed_origin(request, origin):
    if not origin:
        return True
    target = urlsplit(origin)
    allowed = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    configured = os.getenv("PUBLIC_URL")
    if configured:
        allowed.add(urlsplit(configured).netloc)
    return target.scheme in {"http", "https"} and target.netloc in allowed


@app.middleware("http")
async def same_origin(request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and not allowed_origin(
        request, request.headers.get("origin")
    ):
        return Response(status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(IntegrityError)
def conflict(_request, _error):
    return Response(
        content='{"detail":"This record already exists or is in use."}',
        media_type="application/json",
        status_code=409,
    )


def public_record(item, exclude=()):
    values = {
        column.key: getattr(item, column.key)
        for column in item.__table__.columns
        if column.key not in exclude
    }
    return jsonable_encoder(
        values,
        custom_encoder={
            datetime: lambda value: value.replace(tzinfo=timezone.utc).isoformat()
        },
    )


@app.get("/api/health")
def health(db: Db):
    db.execute(select(1))
    return {"status": "ok"}


@app.post("/api/auth/register", status_code=201)
def register(data: schemas.Register, request: Request, response: Response, db: Db):
    limit(request, "register")
    user = User(
        name=data.name.strip(), email=data.email, password=PASSWORDS.hash(data.password)
    )
    db.add(user)
    db.flush()
    login_cookie(db, user, response, request_secure(request))
    db.commit()
    return {"id": user.id}


@app.post("/api/auth/login")
def login(data: schemas.Credentials, request: Request, response: Response, db: Db):
    limit(request, "login", 15)
    user = db.scalar(select(User).where(User.email == data.email))
    if user is None or user.demo or not check_password(user.password, data.password):
        raise HTTPException(401, "Email or password is incorrect.")
    login_cookie(db, user, response, request_secure(request))
    db.commit()
    return {"id": user.id}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Db):
    secret = request.cookies.get(COOKIE)
    if secret:
        db.execute(
            delete(AuthToken).where(
                AuthToken.digest == digest(secret), AuthToken.purpose == "session"
            )
        )
        db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


class ResetRequest(schemas.BaseModel):
    email: str = schemas.Field(min_length=3, max_length=254)


@app.post("/api/auth/reset-request")
def reset_request(data: ResetRequest, request: Request, db: Db):
    limit(request, "reset", 5)
    user = db.scalar(
        select(User).where(
            User.email == data.email.strip().lower(), User.demo.is_(False)
        )
    )
    host = os.getenv("SMTP_HOST")
    development = os.getenv("DEV_RESET_TOKENS") == "1"
    if user and (host or development):
        db.execute(
            delete(AuthToken).where(
                AuthToken.user_id == user.id, AuthToken.purpose == "reset"
            )
        )
        secret = token(db, user.id, "reset", timedelta(minutes=30))
        db.commit()
        if host:
            message = EmailMessage()
            message["To"], message["From"], message["Subject"] = (
                user.email,
                os.environ["SMTP_FROM"],
                "Reset your DinePilot password",
            )
            message.set_content(
                f"Open {os.environ['PUBLIC_URL'].rstrip('/')}/login?reset={secret} within 30 minutes."
            )
            with smtplib.SMTP(
                host, int(os.getenv("SMTP_PORT", "587")), timeout=8
            ) as mail:
                mail.starttls()
                if os.getenv("SMTP_USER"):
                    mail.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                mail.send_message(message)
        elif development:
            return {"ok": True, "development_token": secret}
    return {"ok": True}


@app.post("/api/auth/reset")
def reset(data: schemas.ResetPassword, request: Request, db: Db):
    limit(request, "reset-confirm", 15)
    entry = db.scalar(
        select(AuthToken)
        .where(AuthToken.digest == digest(data.token))
        .with_for_update()
    )
    if not entry or entry.purpose != "reset" or entry.expires_at <= now():
        raise HTTPException(400, "This reset link is invalid or has expired.")
    user = db.get(User, entry.user_id)
    user.password = PASSWORDS.hash(data.password)
    db.execute(delete(AuthToken).where(AuthToken.user_id == user.id))
    db.commit()
    return {"ok": True}


@app.post("/api/demo")
def demo(request: Request, response: Response, db: Db):
    current = lookup_user(db, request.cookies.get(COOKIE))
    if current:
        if current.demo:
            return {"id": current.id}
        raise HTTPException(
            409, "Sign out or use a private browser window to open a separate demo."
        )
    limit(request, "demo", 8)
    owner = User(
        name="Alex Morgan",
        email=f"{secrets.token_hex(12)}@demo.invalid",
        password="demo-disabled",
        demo=True,
    )
    db.add(owner)
    db.flush()
    branch = seed_demo(db, owner)
    login_cookie(db, owner, response, request_secure(request))
    db.commit()
    return {"id": owner.id, "branch": branch.id}


class DemoRole(schemas.BaseModel):
    role: Literal["owner", "manager", "waiter", "cleaner", "receptionist"]


@app.post("/api/demo/role")
def demo_role(
    data: DemoRole, request: Request, response: Response, user: Actor, db: Db
):
    if not user.demo:
        raise HTTPException(403, "Role switching is only available in the demo.")
    member = next(iter(memberships(db, user)), None)
    restaurant = db.get(Restaurant, member.restaurant_id) if member else None
    if not restaurant or not restaurant.demo:
        raise HTTPException(403, "Demo membership is required.")
    target = db.scalar(
        select(Staff)
        .where(Staff.restaurant_id == restaurant.id, Staff.role == data.role)
        .limit(1)
    )
    if not target:
        raise HTTPException(404, "This demo role is unavailable.")
    account = db.get(User, target.user_id)
    if not account.demo:
        raise HTTPException(403, "Demo account is required.")
    db.execute(
        delete(AuthToken).where(AuthToken.digest == digest(request.cookies[COOKIE]))
    )
    login_cookie(db, account, response, request_secure(request))
    db.commit()
    return {"ok": True}


class DemoBooking(schemas.BaseModel):
    restaurant: schemas.Name
    email: str = schemas.Field(min_length=3, max_length=254)


@app.post("/api/demo-request", status_code=201)
def request_demo(data: DemoBooking, request: Request, db: Db):
    limit(request, "demo-request", 5)
    email = data.email.strip()
    if "@" not in email or any(c.isspace() for c in email):
        raise HTTPException(422, "Enter a valid work email.")
    db.add(DemoRequest(restaurant=data.restaurant, email=email))
    db.commit()
    return {"ok": True}


@app.get("/api/me")
def me(user: Actor, db: Db):
    restaurants = {member.restaurant_id for member in memberships(db, user)}
    query = select(Branch).order_by(Branch.id)
    if not user.platform_admin:
        query = query.where(Branch.restaurant_id.in_(restaurants))
    branches = []
    for branch in db.scalars(query):
        try:
            _, role, _ = branch_access(db, user, branch.id)
        except HTTPException:
            continue
        restaurant = db.get(Restaurant, branch.restaurant_id)
        branches.append(
            {
                "id": branch.id,
                "name": branch.name,
                "restaurant": restaurant.name,
                "restaurant_id": restaurant.id,
                "role": role,
                "demo": restaurant.demo,
            }
        )
    return {"id": user.id, "name": user.name, "demo": user.demo, "branches": branches}


@app.post("/api/onboard", status_code=201)
def onboard(data: schemas.Onboard, user: Actor, db: Db):
    if user.demo:
        raise HTTPException(403, "Create an account to onboard a restaurant.")
    restaurant = Restaurant(name=data.name.strip())
    db.add(restaurant)
    db.flush()
    branch = Branch(name=data.branch.strip(), restaurant_id=restaurant.id)
    db.add_all(
        [
            branch,
            Staff(user_id=user.id, restaurant_id=restaurant.id, role="owner"),
            Subscription(restaurant_id=restaurant.id),
        ]
    )
    db.flush()
    audit(db, branch.id, user.id, "Restaurant onboarded", restaurant.name)
    db.commit()
    return {"id": branch.id}


@app.post("/api/branches/{branch_id}/branches", status_code=201)
def create_branch(branch_id: int, data: schemas.NewBranch, user: Actor, db: Db):
    current, _, _ = branch_access(db, user, branch_id, {"owner", "platform_admin"})
    branch = Branch(
        name=data.name.strip(),
        restaurant_id=current.restaurant_id,
        timezone=current.timezone,
    )
    db.add(branch)
    db.flush()
    audit(db, branch.id, user.id, "Branch created", branch.name)
    db.commit()
    return {"id": branch.id}


@app.get("/api/branches/{branch_id}/snapshot")
def snapshot(branch_id: int, user: Actor, db: Db):
    branch, role, member = branch_access(db, user, branch_id)
    tables = rows(db, Table, branch_id)
    sessions = rows(db, Occupancy, branch_id)
    active = {item.table_id: item for item in sessions if item.ended_at is None}
    staff = rows(db, Staff, branch_id)
    people = {item.id: db.get(User, item.user_id).name for item in staff}
    alerts = rows(db, Alert, branch_id)
    tasks = rows(db, Task, branch_id)
    queue = rows(db, Waiting, branch_id)
    waiting = [item for item in queue if item.status in {"waiting", "ready"}]
    current = now()
    from .insights import local_period

    day_start, day_end, _ = local_period(branch.timezone, "day")
    completed = [
        item
        for item in sessions
        if item.ended_at and day_start <= item.ended_at < day_end
    ]
    orders = [
        item
        for item in rows(db, Order, branch_id)
        if day_start <= item.paid_at < day_end
    ]
    cameras = rows(db, Camera, branch_id)
    activity = list(
        db.scalars(
            select(Audit)
            .where(Audit.branch_id == branch_id)
            .order_by(Audit.id.desc())
            .limit(8)
        )
    )
    linked_cameras = {}
    for region, camera in db.execute(
        select(Region, Camera)
        .join(Camera)
        .where(Camera.branch_id == branch_id, Camera.active.is_(True))
    ):
        linked_cameras.setdefault(region.table_id, []).append(camera)
    response_tables = []
    for table in tables:
        payload = public_record(table)
        feeds = linked_cameras.get(table.id, [])
        payload["camera_offline"] = bool(
            feeds
            and all(
                not c.last_seen_at or (current - c.last_seen_at).total_seconds() > 120
                for c in feeds
            )
        )
        payload["waiter"] = people.get(table.waiter_id)
        payload["occupied_since"] = (
            public_record(active[table.id])["started_at"]
            if table.id in active
            else None
        )
        payload["attention"] = any(
            a.key == f"service:{table.id}" and a.status != "resolved" for a in alerts
        )
        response_tables.append(payload)
    branch_info = public_record(branch, () if role in FRONT_DESK else ("queue_key",))
    if role in FRONT_DESK:
        branch_info["restaurant_queue_key"] = db.scalar(
            select(Branch.queue_key)
            .where(Branch.restaurant_id == branch.restaurant_id)
            .order_by(Branch.id)
            .limit(1)
        )
    return {
        "branch": branch_info,
        "role": role,
        "restaurant": public_record(db.get(Restaurant, branch.restaurant_id)),
        "tables": response_tables,
        "staff": [{**public_record(item), "name": people[item.id]} for item in staff],
        "queue": [
            {
                **public_record(item, ("phone_encrypted", "ticket")),
                "suggestions": recommendations(
                    db, branch_id, item.party, branch.default_dining_minutes
                ),
            }
            for item in waiting
        ]
        if role in FRONT_DESK
        else [],
        "alerts": [public_record(item) for item in reversed(alerts[-100:])],
        "tasks": [
            public_record(item)
            for item in reversed(tasks)
            if role in MANAGERS
            or item.assignee_id is None
            or (member and item.assignee_id == member.id)
        ],
        "activity": [public_record(item) for item in activity],
        "reservations": [
            public_record(item)
            for item in rows(db, Reservation, branch_id)
            if item.ends_at >= current
        ]
        if role in FRONT_DESK
        else [],
        "cameras": [
            {
                **public_record(item, ("agent_digest",)),
                "online": bool(
                    item.last_seen_at
                    and (current - item.last_seen_at).total_seconds() <= 120
                ),
            }
            for item in cameras
        ]
        if role in MANAGERS
        else [],
        "metrics": {
            "total": len(tables),
            "available": sum(t.status == "available" for t in tables),
            "occupied": len(active),
            "cleaning": sum(t.status == "cleaning" for t in tables),
            "waiting": len(waiting),
            "waiting_guests": sum(item.party for item in waiting),
            "avg_wait": round(
                sum(elapsed(current, item.created_at) for item in waiting)
                / len(waiting)
            )
            if waiting
            else None,
            "avg_dining": round(
                sum(elapsed(item.ended_at, item.started_at) for item in completed)
                / len(completed)
            )
            if completed
            else None,
            "turnover": round(len(completed) / len(tables), 1) if tables else None,
            "alerts": sum(item.status != "resolved" for item in alerts),
            "tasks": sum(item.status != "done" for item in tasks),
            "revenue": sum(item.amount_minor for item in orders) if orders else None,
        },
    }


@app.post("/api/branches/{branch_id}/tables", status_code=201)
def add_table(branch_id: int, data: schemas.NewTable, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS, lock=True)
    count = len(rows(db, Table, branch_id))
    if data.waiter_id is not None:
        find(db, Staff, branch_id, data.waiter_id)
    item = Table(
        branch_id=branch_id,
        **data.model_dump(),
        x=5 + count % 5 * 19,
        y=13 + (count // 5 % 4) * 21,
        w=14,
        h=14,
    )
    db.add(item)
    audit(db, branch_id, user.id, "Table added", item.label)
    db.commit()
    return public_record(item)


@app.patch("/api/branches/{branch_id}/tables/{table_id}/layout")
def layout(branch_id: int, table_id: int, data: schemas.Layout, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS, lock=True)
    table = find(db, Table, branch_id, table_id)
    for key, value in data.model_dump().items():
        setattr(table, key, value)
    table.x, table.y = min(table.x, 100 - table.w), min(table.y, 100 - table.h)
    audit(db, branch_id, user.id, "Floor layout updated", table.label)
    db.commit()
    return public_record(table)


@app.post("/api/branches/{branch_id}/tables/{table_id}/action")
def table_action(
    branch_id: int, table_id: int, data: schemas.TableAction, user: Actor, db: Db
):
    branch, _, _ = branch_access(
        db,
        user,
        branch_id,
        {
            "clean": MANAGERS | {"cleaner"},
            "service": MANAGERS | {"waiter"},
            "arrive": FRONT_DESK,
            "depart": FRONT_DESK | {"waiter"},
            "reserve": FRONT_DESK,
            "release": FRONT_DESK,
            "unknown": MANAGERS,
        }[data.action],
        lock=True,
    )
    restaurant = db.get(Restaurant, branch.restaurant_id)
    if data.source == "demo" and not restaurant.demo:
        raise HTTPException(403, "Simulation is only available in the demo restaurant.")
    table = find(db, Table, branch_id, table_id)
    action, previous = data.action, table.status
    valid = {
        "arrive": {"available", "reserved", "unknown"},
        "depart": {"occupied"},
        "clean": {"cleaning"},
        "service": {"occupied"},
        "reserve": {"available"},
        "release": {"reserved", "unknown"},
        "unknown": {"available", "reserved"},
    }
    if previous not in valid[action]:
        raise HTTPException(
            409, "That action is unavailable for the table's current status."
        )
    if data.party and data.party > table.capacity:
        raise HTTPException(422, "This party exceeds table capacity.")
    if action == "service":
        table.last_service_at = now()
    else:
        target = {
            "arrive": "occupied",
            "depart": "cleaning",
            "clean": "available",
            "reserve": "reserved",
            "release": "available",
            "unknown": "unknown",
        }[action]
        transition(
            db, table, target, data.party, "demo" if restaurant.demo else "manual"
        )
        table.manual_until = now() + timedelta(minutes=5)
        if action == "reserve":
            db.add(
                Reservation(
                    branch_id=branch_id,
                    table_id=table_id,
                    name="Reserved party",
                    party=data.party or table.capacity,
                    starts_at=now(),
                    ends_at=now() + timedelta(minutes=60),
                )
            )
        if action in {"arrive", "release"} and previous == "reserved":
            for booking in rows(db, Reservation, branch_id):
                if (
                    booking.table_id == table_id
                    and booking.starts_at <= now() < booking.ends_at
                    and booking.status == "booked"
                ):
                    booking.status = "seated" if action == "arrive" else "cancelled"
    labels = {
        "arrive": "Party seated",
        "depart": "Cleaning requested",
        "clean": "Reset confirmed",
        "service": "Staff interaction logged",
        "reserve": "Reservation added",
        "release": "Table released",
        "unknown": "Table marked unknown",
    }
    audit(db, branch_id, user.id, labels[action], f"Table {table.label}")
    refresh_alerts(db, branch)
    db.commit()
    return {"ok": True}


@app.post("/api/branches/{branch_id}/staff", status_code=201)
def add_staff(branch_id: int, data: schemas.NewStaff, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, MANAGERS, lock=True)
    if user.demo:
        raise HTTPException(
            403, "Staff login creation is available in a real restaurant."
        )
    staff_user = db.scalar(select(User).where(User.email == data.email))
    if staff_user and staff_user.demo:
        raise HTTPException(409, "This email cannot be added.")
    if staff_user is None:
        staff_user = User(
            name=data.name.strip(),
            email=data.email,
            password=PASSWORDS.hash(data.password),
        )
        db.add(staff_user)
        db.flush()
    member = Staff(
        user_id=staff_user.id,
        restaurant_id=branch.restaurant_id,
        branch_id=branch_id,
        role=data.role,
        section=data.section,
    )
    db.add(member)
    audit(db, branch_id, user.id, "Staff access added", staff_user.name)
    db.commit()
    return {"id": member.id}


class Assignment(schemas.BaseModel):
    staff_id: int | None = None


@app.patch("/api/branches/{branch_id}/tables/{table_id}/waiter")
def assign_waiter(branch_id: int, table_id: int, data: Assignment, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS, lock=True)
    table = find(db, Table, branch_id, table_id)
    if data.staff_id and find(db, Staff, branch_id, data.staff_id).role != "waiter":
        raise HTTPException(422, "Choose a waiter assigned to this branch.")
    table.waiter_id = data.staff_id
    audit(db, branch_id, user.id, "Waiter assignment updated", table.label)
    db.commit()
    return {"ok": True}


@app.post("/api/branches/{branch_id}/tasks", status_code=201)
def add_task(branch_id: int, data: schemas.NewTask, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS, lock=True)
    if data.assignee_id is not None:
        find(db, Staff, branch_id, data.assignee_id)
    task = Task(
        branch_id=branch_id,
        title=data.title.strip(),
        assignee_id=data.assignee_id,
        due_at=now() + timedelta(minutes=data.minutes),
    )
    db.add(task)
    audit(db, branch_id, user.id, "Task created", task.title)
    db.commit()
    return public_record(task)


class TaskUpdate(schemas.BaseModel):
    status: Literal["in_progress", "done"]


@app.patch("/api/branches/{branch_id}/tasks/{task_id}")
def update_task(branch_id: int, task_id: int, data: TaskUpdate, user: Actor, db: Db):
    branch, role, member = branch_access(db, user, branch_id, lock=True)
    task = find(db, Task, branch_id, task_id)
    if role not in MANAGERS and (
        member is None or task.assignee_id not in {None, member.id}
    ):
        raise HTTPException(403, "This task is assigned to another staff member.")
    if task.status == "done":
        raise HTTPException(409, "This task is already complete.")
    if task.kind == "cleaning" and role not in MANAGERS | {"cleaner"}:
        raise HTTPException(403, "Cleaning tasks require cleaning staff or a manager.")
    if task.assignee_id is None and member and member.branch_id == branch_id:
        task.assignee_id = member.id
    task.status = data.status
    if data.status == "done":
        task.completed_at = now()
        if task.kind == "cleaning" and task.table_id:
            transition(db, find(db, Table, branch_id, task.table_id), "available")
    audit(db, branch_id, user.id, "Task updated", f"{task.title} · {data.status}")
    refresh_alerts(db, branch)
    db.commit()
    return {"ok": True}


@app.get("/api/branches/{branch_id}/alerts/central")
def central_alerts(branch_id: int, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, MANAGERS)
    combined = []
    for location in db.scalars(
        select(Branch).where(Branch.restaurant_id == branch.restaurant_id)
    ):
        try:
            branch_access(db, user, location.id, MANAGERS)
        except HTTPException:
            continue
        for item in db.scalars(
            select(Alert)
            .where(Alert.branch_id == location.id, Alert.status != "resolved")
            .order_by(Alert.id.desc())
            .limit(100)
        ):
            combined.append({**public_record(item), "branch": location.name})
    return sorted(combined, key=lambda event: event["created_at"], reverse=True)


class AlertUpdate(schemas.BaseModel):
    status: Literal["acknowledged", "resolved"]


@app.patch("/api/branches/{branch_id}/alerts/{alert_id}")
def update_alert(branch_id: int, alert_id: int, data: AlertUpdate, user: Actor, db: Db):
    branch_access(db, user, branch_id, FRONT_DESK | {"waiter", "cleaner"}, lock=True)
    item = find(db, Alert, branch_id, alert_id)
    if item.status == "resolved":
        raise HTTPException(409, "This alert is already resolved.")
    item.status = data.status
    if data.status == "resolved":
        item.resolved_at = now()
    audit(db, branch_id, user.id, "Alert updated", item.title)
    db.commit()
    return {"ok": True}


def join_queue(db, branch, data, user_id=None):
    phone = None
    if data.notification_channel and (not data.phone or not data.consent):
        raise HTTPException(
            422,
            "Provide your phone number and consent to receive a table-ready notification.",
        )
    if data.notification_channel and not integrations.available(
        data.notification_channel, "ready"
    ):
        raise HTTPException(422, "This notification channel is unavailable.")
    if data.phone and data.phone.strip():
        if not data.consent:
            raise HTTPException(422, "Consent is required to collect a phone number.")
        key = os.getenv("PII_ENCRYPTION_KEY")
        if not key:
            raise HTTPException(
                503, "Phone collection is disabled. Join without a number."
            )
        phone = (
            Fernet(key)
            .encrypt(
                (
                    normalize_phone(data.phone)
                    if data.notification_channel
                    else data.phone.strip()
                ).encode()
            )
            .decode()
        )
    item = Waiting(
        branch_id=branch.id,
        name=data.name.strip(),
        party=data.party,
        phone_encrypted=phone,
        notification_channel=data.notification_channel,
    )
    db.add(item)
    audit(db, branch.id, user_id, "Party joined the queue", f"{item.party} guests")
    refresh_alerts(db, branch)
    db.commit()
    return {"ticket": item.ticket}


@app.post("/api/branches/{branch_id}/queue", status_code=201)
def staff_join(branch_id: int, data: schemas.QueueJoin, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, FRONT_DESK, lock=True)
    return join_queue(db, branch, data, user.id)


@app.patch("/api/branches/{branch_id}/queue/{item_id}")
def queue_action(
    branch_id: int, item_id: int, data: schemas.QueueAction, user: Actor, db: Db
):
    branch, _, _ = branch_access(db, user, branch_id, FRONT_DESK, lock=True)
    item = find(db, Waiting, branch_id, item_id)
    if item.status not in {"waiting", "ready"}:
        raise HTTPException(409, "This party has already left the queue.")
    options = recommendations(db, branch_id, item.party, branch.default_dining_minutes)
    if data.status == "ready" and not options:
        raise HTTPException(409, "There is no qualifying table available right now.")
    if data.status == "seated":
        requested = set(data.tables)
        if not requested or not any(
            set(option["tables"]) == requested for option in options
        ):
            raise HTTPException(
                409, "Choose a currently available table or combination."
            )
        remaining = item.party
        for index, table_id in enumerate(sorted(requested)):
            table = find(db, Table, branch_id, table_id)
            assigned = min(table.capacity, remaining - (len(requested) - index - 1))
            remaining -= assigned
            transition(
                db,
                table,
                "occupied",
                assigned or None,
                "demo" if db.get(Restaurant, branch.restaurant_id).demo else "queue",
            )
    if data.status == "ready" and item.notification_channel and item.phone_encrypted:
        enqueue(db, branch, item.notification_channel, waiting=item)
    item.status, item.updated_at = data.status, now()
    if item.status in {"seated", "cancelled"}:
        item.phone_encrypted = None
    audit(db, branch_id, user.id, f"Queue party {item.status}", f"{item.party} guests")
    refresh_alerts(db, branch)
    db.commit()
    return {"ok": True}


def public_branch(db, key, lock=False):
    query = select(Branch).where(Branch.queue_key == key)
    branch = db.scalar(query)
    if branch and lock:
        lock_branch(db, branch.id)
    if branch is None:
        raise HTTPException(404, "This queue link is unavailable.")
    return branch


@app.get("/api/guest/{key}")
def guest_info(key: str, db: Db):
    branch = public_branch(db, key)
    restaurant = db.get(Restaurant, branch.restaurant_id)
    return {
        "name": restaurant.name,
        "branch": branch.name,
        "demo": restaurant.demo,
        "channels": [
            c for c in ("sms", "whatsapp") if integrations.available(c, "ready")
        ]
        if not restaurant.demo
        else [],
        "delivery_mode": integrations.delivery_mode(),
        "phone_enabled": bool(os.getenv("PII_ENCRYPTION_KEY")) and not restaurant.demo,
    }


@app.post("/api/guest/{key}", status_code=201)
def guest_join(key: str, data: schemas.QueueJoin, request: Request, db: Db):
    limit(request, "guest", 12)
    branch = public_branch(db, key, lock=True)
    if data.phone and db.get(Restaurant, branch.restaurant_id).demo:
        raise HTTPException(422, "The demo queue accepts names and party sizes only.")
    return join_queue(db, branch, data)


def ticket_record(db, branch, ticket):
    entry = db.scalar(
        select(Waiting).where(Waiting.ticket == ticket, Waiting.branch_id == branch.id)
    )
    if not entry:
        raise HTTPException(404, "Ticket not found.")
    return entry


@app.get("/api/guest/{key}/{ticket}")
def guest_position(key: str, ticket: str, db: Db):
    branch = public_branch(db, key)
    entry = ticket_record(db, branch, ticket)
    waiting = [
        item
        for item in rows(db, Waiting, branch.id)
        if item.status in {"waiting", "ready"}
    ]
    position = next(
        (index + 1 for index, item in enumerate(waiting) if item.id == entry.id), None
    )
    estimate = None
    if position is not None:
        ready = recommendations(
            db, branch.id, entry.party, branch.default_dining_minutes
        )
        if ready and position == 1:
            estimate = [0, 5]
        else:
            recent = [
                elapsed(item.updated_at, item.created_at)
                for item in rows(db, Waiting, branch.id)
                if item.status == "seated"
                and item.updated_at
                and item.created_at >= now() - timedelta(days=30)
            ]
            if len(recent) >= 5:
                typical = round(sorted(recent)[len(recent) // 2])
                estimate = [max(0, typical - 5), typical + 10]
    return {
        "position": position,
        "estimate": estimate,
        "status": entry.status,
        "party": entry.party,
    }


@app.delete("/api/guest/{key}/{ticket}")
def guest_cancel(key: str, ticket: str, db: Db):
    branch = public_branch(db, key, lock=True)
    entry = ticket_record(db, branch, ticket)
    if entry.status in {"waiting", "ready"}:
        entry.status, entry.updated_at, entry.phone_encrypted = "cancelled", now(), None
        audit(db, branch.id, None, "Guest cancelled queue ticket")
        refresh_alerts(db, branch)
        db.commit()
    return {"ok": True}


@app.post("/api/branches/{branch_id}/reservations", status_code=201)
def reserve(branch_id: int, data: schemas.NewReservation, user: Actor, db: Db):
    branch_access(db, user, branch_id, FRONT_DESK, lock=True)
    table = find(db, Table, branch_id, data.table_id)
    start, end = [
        stamp.astimezone(timezone.utc).replace(tzinfo=None) if stamp.tzinfo else stamp
        for stamp in (data.starts_at, data.ends_at)
    ]
    if end <= start or end <= now() or data.party > table.capacity:
        raise HTTPException(422, "Check the reservation times and table capacity.")
    if any(
        r.table_id == table.id
        and r.status == "booked"
        and r.starts_at < end
        and start < r.ends_at
        for r in rows(db, Reservation, branch_id)
    ):
        raise HTTPException(409, "This table has an overlapping reservation.")
    item = Reservation(
        branch_id=branch_id,
        table_id=table.id,
        name=data.name.strip(),
        party=data.party,
        starts_at=start,
        ends_at=end,
    )
    db.add(item)
    audit(db, branch_id, user.id, "Reservation added", table.label)
    db.commit()
    return public_record(item)


@app.patch("/api/branches/{branch_id}/settings")
def update_settings(branch_id: int, data: schemas.Settings, user: Actor, db: Db):
    branch, role, _ = branch_access(db, user, branch_id, MANAGERS, lock=True)
    try:
        ZoneInfo(data.timezone)
    except ZoneInfoNotFoundError:
        raise HTTPException(
            422, "Use an IANA time zone such as Asia/Kolkata."
        ) from None
    restaurant = db.get(Restaurant, branch.restaurant_id)
    for key, value in data.model_dump().items():
        if hasattr(branch, key):
            setattr(branch, key, value)
        elif role in {"owner", "platform_admin"}:
            setattr(restaurant, key, value)
    audit(db, branch_id, user.id, "Operational settings updated")
    refresh_alerts(db, branch)
    db.commit()
    return {"ok": True}


class Payment(schemas.BaseModel):
    table_id: int
    amount_minor: int = schemas.Field(gt=0, le=100000000)


@app.post("/api/branches/{branch_id}/orders", status_code=201)
def record_payment(branch_id: int, data: Payment, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS, lock=True)
    table = find(db, Table, branch_id, data.table_id)
    session = db.scalar(
        select(Occupancy).where(
            Occupancy.table_id == table.id, Occupancy.ended_at.is_(None)
        )
    )
    if session is None:
        raise HTTPException(409, "Seat a party before recording its payment.")
    existing = db.scalar(select(Order).where(Order.occupancy_id == session.id))
    if existing and existing.amount_minor != data.amount_minor:
        raise HTTPException(
            409, "This dining session already has a different payment total."
        )
    if not existing:
        existing = Order(
            branch_id=branch_id,
            occupancy_id=session.id,
            amount_minor=data.amount_minor,
            paid_at=now(),
        )
        db.add(existing)
        audit(db, branch_id, user.id, "Payment recorded", table.label)
        db.commit()
    return public_record(existing)


def version_for(secret, branch_id):
    with Session() as db:
        user = lookup_user(db, secret)
        if not user:
            return None
        try:
            branch_access(db, user, branch_id)
        except HTTPException:
            return None
        return (
            db.scalar(select(func.max(Audit.id)).where(Audit.branch_id == branch_id))
            or 0
        )


@app.websocket("/api/branches/{branch_id}/live")
async def live(websocket: WebSocket, branch_id: int):
    if not allowed_origin(websocket, websocket.headers.get("origin")):
        await websocket.close(code=1008)
        return
    secret = websocket.cookies.get(COOKIE)
    version = await asyncio.to_thread(version_for, secret, branch_id)
    if version is None:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            await websocket.send_json({"version": version})
            while True:
                try:
                    await asyncio.wait_for(websocket.receive_text(), timeout=2)
                except TimeoutError:
                    pass
                updated = await asyncio.to_thread(version_for, secret, branch_id)
                if updated is None:
                    await websocket.close(code=1008)
                    return
                if updated != version:
                    version = updated
                    break
                await asyncio.sleep(0.25)
    except (WebSocketDisconnect, RuntimeError):
        return


from .insights import router as insights_router
from .vision import router as vision_router

app.include_router(insights_router)
app.include_router(vision_router)

from .billing import router as billing_router
from .delivery import router as delivery_router

app.include_router(billing_router)
app.include_router(delivery_router)


@app.get("/api/guest-restaurant/{key}")
def guest_restaurant(key: str, db: Db):
    location = public_branch(db, key)
    restaurant = db.get(Restaurant, location.restaurant_id)
    locations = db.scalars(
        select(Branch).where(Branch.restaurant_id == restaurant.id).order_by(Branch.id)
    )
    return {
        "name": restaurant.name,
        "demo": restaurant.demo,
        "branches": [{"name": item.name, "key": item.queue_key} for item in locations],
    }


@app.get("/api/admin")
def admin_overview(user: Actor, db: Db):
    if not user.platform_admin:
        raise HTTPException(403, "Platform administrator access is required.")
    tenants = db.execute(
        select(
            Restaurant.name,
            Restaurant.demo,
            Subscription.plan,
            Subscription.status,
            func.count(Branch.id),
        )
        .join(Subscription, Subscription.restaurant_id == Restaurant.id)
        .outerjoin(Branch, Branch.restaurant_id == Restaurant.id)
        .group_by(Restaurant.id, Subscription.id)
        .order_by(Restaurant.id.desc())
        .limit(100)
    )
    requests = db.scalars(
        select(DemoRequest).order_by(DemoRequest.id.desc()).limit(100)
    )
    return {
        "restaurants": [
            {
                "name": name,
                "demo": demo,
                "plan": plan,
                "status": status,
                "branches": count,
            }
            for name, demo, plan, status, count in tenants
        ],
        "requests": [public_record(item) for item in requests],
    }
