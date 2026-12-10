from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select

from .db import now
from .models import Alert, Audit, Occupancy, Reservation, Staff, Table, Task, Waiting


def rows(db, model, branch_id):
    return list(
        db.scalars(select(model).where(model.branch_id == branch_id).order_by(model.id))
    )


def find(db, model, branch_id, item_id):
    item = db.get(model, item_id)
    if item is None or item.branch_id != branch_id:
        raise HTTPException(404, "Record not found.")
    return item


def audit(db, branch_id, user_id, action, detail=""):
    db.add(Audit(branch_id=branch_id, user_id=user_id, action=action, detail=detail))


def elapsed(later, earlier):
    return max(0, (later - earlier).total_seconds() / 60)


def alert(db, branch_id, key, title, detail, priority="medium"):
    query = select(Alert).where(
        Alert.branch_id == branch_id, Alert.key == key, Alert.condition_active.is_(True)
    )
    if db.scalar(query) is None:
        db.add(
            Alert(
                branch_id=branch_id,
                key=key,
                title=title,
                detail=detail,
                priority=priority,
            )
        )
        if key.startswith("service:"):
            audit(db, branch_id, None, "Service attention alert opened", title)
        return True
    return False


def resolve(db, branch_id, key):
    for item in db.scalars(
        select(Alert).where(
            Alert.branch_id == branch_id,
            Alert.key == key,
            Alert.condition_active.is_(True),
        )
    ):
        item.condition_active = False
        if item.status != "resolved":
            item.status, item.resolved_at = "resolved", now()


def transition(db, table, status, party=None, source="manual"):
    previous = table.status
    if previous == status:
        return
    branch_id, table_id = table.branch_id, table.id
    current = db.scalar(
        select(Occupancy).where(
            Occupancy.table_id == table_id, Occupancy.ended_at.is_(None)
        )
    )
    timestamp = now()
    if status == "occupied":
        db.add(
            Occupancy(
                table_id=table_id, branch_id=branch_id, party=party, source=source
            )
        )
        table.last_service_at = None
    if current and status != "occupied":
        current.ended_at = timestamp
        resolve(db, branch_id, f"service:{table_id}")
    if status == "cleaning":
        cleaners = [
            item for item in rows(db, Staff, branch_id) if item.role == "cleaner"
        ]
        if not any(
            t.table_id == table_id and t.kind == "cleaning" and t.status != "done"
            for t in rows(db, Task, branch_id)
        ):
            db.add(
                Task(
                    branch_id=branch_id,
                    table_id=table_id,
                    title=f"Reset table {table.label}",
                    kind="cleaning",
                    assignee_id=cleaners[0].id if cleaners else None,
                    due_at=timestamp + timedelta(minutes=8),
                )
            )
        alert(
            db,
            branch_id,
            f"clean:{table_id}",
            f"Table {table.label} needs cleaning",
            "Confirm the reset before seating another party.",
        )
    if previous == "cleaning" and status != "cleaning":
        if status != "available":
            raise HTTPException(
                409, "Confirm cleaning before changing this table's status."
            )
        last = db.scalar(
            select(Occupancy)
            .where(Occupancy.table_id == table_id, Occupancy.ended_at.is_not(None))
            .order_by(Occupancy.id.desc())
        )
        if last and last.cleaned_at is None:
            last.cleaned_at = timestamp
        for task in rows(db, Task, branch_id):
            if (
                task.kind == "cleaning"
                and task.table_id == table_id
                and task.status != "done"
            ):
                task.status, task.completed_at = "done", timestamp
        resolve(db, branch_id, f"clean:{table_id}")
    table.status = status


def recommendations(db, branch_id, party, minutes):
    future = now() + timedelta(minutes=minutes)
    reservations = {
        r.table_id
        for r in rows(db, Reservation, branch_id)
        if r.status == "booked" and r.starts_at <= future and r.ends_at >= now()
    }
    candidates = [
        t
        for t in rows(db, Table, branch_id)
        if t.status == "available" and t.id not in reservations
    ]
    options = [([t.id], t.capacity) for t in candidates if t.capacity >= party]
    groups = {t.combine_group for t in candidates if t.combine_group}
    for group in sorted(groups):
        members = [t for t in candidates if t.combine_group == group]
        if 1 < len(members) <= party and max(
            t.capacity for t in members
        ) < party <= sum(t.capacity for t in members):
            options.append(([t.id for t in members], sum(t.capacity for t in members)))
    options.sort(key=lambda option: (option[1] - party, len(option[0]), option[0]))
    return [{"tables": ids, "capacity": capacity} for ids, capacity in options]


def refresh_alerts(db, branch):
    timestamp = now()
    active = {}
    for table in rows(db, Table, branch.id):
        session = db.scalar(
            select(Occupancy).where(
                Occupancy.table_id == table.id, Occupancy.ended_at.is_(None)
            )
        )
        if (
            table.status == "occupied"
            and session
            and not table.last_service_at
            and elapsed(timestamp, session.started_at) >= branch.service_minutes
        ):
            active[f"service:{table.id}"] = (
                f"Table {table.label} is awaiting attention",
                "No staff interaction has been recorded.",
                "high",
            )
    waiting = [
        item for item in rows(db, Waiting, branch.id) if item.status == "waiting"
    ]
    for entry in waiting:
        if elapsed(timestamp, entry.created_at) >= branch.queue_minutes:
            active[f"queue:{entry.id}"] = (
                "A party has exceeded its wait threshold",
                f"{entry.party} guests are still waiting.",
                "high",
            )
    if waiting and any(
        recommendations(db, branch.id, entry.party, branch.default_dining_minutes)
        for entry in waiting
    ):
        active["queue-ready"] = (
            "Tables available for the queue",
            "Review a seating recommendation at the front desk.",
            "low",
        )
    for task in rows(db, Task, branch.id):
        if task.status != "done" and task.due_at and task.due_at < timestamp:
            active[f"task:{task.id}"] = ("A task is overdue", task.title, "medium")
    from .models import Camera

    for camera in rows(db, Camera, branch.id):
        if camera.active and (
            not camera.last_seen_at
            or (timestamp - camera.last_seen_at).total_seconds() > 120
        ):
            active[f"camera:{camera.id}"] = (
                f"{camera.name} is offline",
                "The local agent has not reported recently.",
                "high",
            )
    changed = False
    for key, args in active.items():
        changed = alert(db, branch.id, key, *args) or changed
    for item in rows(db, Alert, branch.id):
        if (
            item.condition_active
            and item.key not in active
            and (
                item.key == "queue-ready"
                or item.key.startswith(("service:", "queue:", "task:", "camera:"))
            )
        ):
            item.condition_active = False
            if item.status != "resolved":
                item.status, item.resolved_at = "resolved", timestamp
                changed = True
    return changed
