"""Run one scheduler per deployment. Database locks serialize branch maintenance."""

import logging
import time

from datetime import timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import delete, select, update

from .auth import lock_branch
from .delivery import enqueue_report, drain
from .db import Session, now
from .insights import local_period, summarize
from .models import Audit, AuthToken, Branch, Report, Restaurant, Waiting
from .operations import audit, refresh_alerts


def tick():
    timestamp = now()
    with Session() as db:
        branches = list(db.scalars(select(Branch.id)))
        db.execute(delete(AuthToken).where(AuthToken.expires_at < timestamp))
        db.commit()
    for branch_id in branches:
        with Session() as db:
            try:
                lock_branch(db, branch_id)
                branch = db.get(Branch, branch_id)
                restaurant = db.get(Restaurant, branch.restaurant_id)
                if refresh_alerts(db, branch):
                    audit(db, branch_id, None, "Operational alerts refreshed")
                cutoff = timestamp - timedelta(days=restaurant.retention_days)
                db.execute(
                    update(Waiting)
                    .where(Waiting.branch_id == branch_id, Waiting.created_at < cutoff)
                    .values(name="Guest", phone_encrypted=None)
                )
                db.execute(
                    delete(Audit).where(
                        Audit.branch_id == branch_id, Audit.created_at < cutoff
                    )
                )
                local_now = timestamp.replace(tzinfo=timezone.utc).astimezone(
                    ZoneInfo(branch.timezone)
                )
                for period, offset in (("day", 1), ("week", local_now.weekday() + 1)):
                    anchor = (
                        (local_now - timedelta(days=offset))
                        .astimezone(timezone.utc)
                        .replace(tzinfo=None)
                    )
                    start, end, tz = local_period(branch.timezone, period, anchor)
                    if end > timestamp:
                        continue
                    query = select(Report.id).where(
                        Report.branch_id == branch_id,
                        Report.period == period,
                        Report.starts_at == start,
                    )
                    if not db.scalar(query):
                        report = Report(
                            branch_id=branch_id,
                            period=period,
                            starts_at=start,
                            values=summarize(db, branch, start, end, tz),
                        )
                        db.add(report)
                        db.flush()
                        enqueue_report(db, branch, report, end)
                db.commit()
            except Exception:
                logging.exception("Branch maintenance failed for branch %s", branch_id)

    drain()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    while True:
        tick()
        time.sleep(30)
