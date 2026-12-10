import secrets
from datetime import timedelta

from .auth import PASSWORDS
from .db import now
from .models import (
    Branch,
    Occupancy,
    Order,
    Reservation,
    Restaurant,
    Staff,
    Subscription,
    Table,
    Task,
    User,
    Waiting,
)
from .operations import audit, refresh_alerts, transition


def seed_demo(db, owner):
    restaurant = Restaurant(name="The Olive Room", demo=True, average_spend=85000)
    db.add(restaurant)
    db.flush()
    branch = Branch(restaurant_id=restaurant.id, name="Indiranagar")
    db.add_all([branch, Subscription(restaurant_id=restaurant.id)])
    db.flush()
    db.add(Staff(restaurant_id=restaurant.id, user_id=owner.id, role="owner"))
    staff = []
    for name, role in [
        ("Aarav Mehta", "manager"),
        ("Maya Shah", "waiter"),
        ("Kabir Rao", "cleaner"),
        ("Riya Das", "receptionist"),
    ]:
        user = User(
            name=name,
            email=f"{secrets.token_hex(12)}@demo.invalid",
            password=PASSWORDS.hash(secrets.token_urlsafe(20)),
            demo=True,
        )
        db.add(user)
        db.flush()
        member = Staff(
            user_id=user.id,
            restaurant_id=restaurant.id,
            branch_id=branch.id,
            role=role,
            section="Main dining",
        )
        db.add(member)
        staff.append(member)
    db.flush()
    timestamp = now()
    tables = []
    occupied = {1, 3, 4, 6, 8, 11, 12, 15, 18, 20}
    for index in range(20):
        number = index + 1
        table = Table(
            branch_id=branch.id,
            label=f"T{number:02}",
            capacity=[2, 4, 4, 6, 2][index % 5],
            x=5 + (index % 5) * 19,
            y=13 + (index // 5) * 21,
            w=14,
            h=14,
            section="Main dining" if index < 10 else "Window seating",
            waiter_id=staff[1].id,
            combine_group="window-pair" if number in {17, 19} else None,
        )
        db.add(table)
        db.flush()
        tables.append(table)
        if number in occupied:
            table.status = "occupied"
            db.add(
                Occupancy(
                    branch_id=branch.id,
                    table_id=table.id,
                    party=min(table.capacity, 4),
                    started_at=timestamp - timedelta(minutes=number * 2 + 3),
                    source="demo",
                )
            )
            if number not in {4, 12}:
                table.last_service_at = timestamp - timedelta(minutes=number)
        if number in {5, 13}:
            transition(db, table, "cleaning", source="demo")
        if number == 9:
            table.status = "reserved"
            db.add(
                Reservation(
                    branch_id=branch.id,
                    table_id=table.id,
                    name="Demo booking",
                    party=2,
                    starts_at=timestamp + timedelta(minutes=30),
                    ends_at=timestamp + timedelta(minutes=90),
                )
            )
    for offset in range(14):
        for index in range(19):
            started = timestamp.replace(
                hour=10 + (index % 11), minute=(index * 7) % 60, second=0, microsecond=0
            ) - timedelta(days=offset)
            duration = 30 + (index * 11 + offset * 3) % 37
            ended = started + timedelta(minutes=duration)
            if ended > timestamp:
                continue
            table = tables[index]
            session = Occupancy(
                branch_id=branch.id,
                table_id=table.id,
                party=min(index % 5 + 1, table.capacity),
                source="demo",
                started_at=started,
                ended_at=ended,
                cleaned_at=min(timestamp, ended + timedelta(minutes=index % 9 + 2)),
            )
            db.add(session)
            db.flush()
            db.add(
                Order(
                    branch_id=branch.id,
                    occupancy_id=session.id,
                    paid_at=ended,
                    amount_minor=65000 * session.party,
                )
            )
    for day in range(1, 8):
        for index in range(5):
            joined = timestamp.replace(
                hour=12 + index, minute=0, second=0, microsecond=0
            ) - timedelta(days=day)
            final_status = "cancelled" if index == day % 5 else "seated"
            db.add(
                Waiting(
                    branch_id=branch.id,
                    name="Simulated guest",
                    party=index + 1,
                    status=final_status,
                    created_at=joined,
                    updated_at=joined
                    + timedelta(minutes=5 + (day * 3 + index * 4) % 24),
                )
            )
    for name, party, minutes in [
        ("Neha P.", 2, 14),
        ("Arjun S.", 4, 8),
        ("Sam K.", 3, 3),
    ]:
        db.add(
            Waiting(
                branch_id=branch.id,
                name=name,
                party=party,
                created_at=timestamp - timedelta(minutes=minutes),
            )
        )
    db.add(
        Task(
            branch_id=branch.id,
            title="Check patio setup",
            assignee_id=staff[1].id,
            due_at=timestamp + timedelta(minutes=15),
        )
    )
    audit(
        db,
        branch.id,
        owner.id,
        "Demo restaurant opened",
        "20 simulated tables are ready to explore.",
    )
    audit(db, branch.id, owner.id, "Party seated", "Table T18 · 4 guests")
    audit(db, branch.id, owner.id, "Cleaning requested", "Table T13")
    db.flush()
    refresh_alerts(db, branch)
    return branch
