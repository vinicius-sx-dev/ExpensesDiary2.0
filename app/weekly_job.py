"""Generate last completed week's snapshots. Schedule Monday; safe to rerun.
No email or AI calls are made by this job. AI remains explicit opt-in in the app.
"""

import logging
import time
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.db import SessionLocal
from app.models import User, WeeklyReport
from app.reporting import build_report
from app.schemas import today


def snapshot(uid, start):
    existing = select(WeeklyReport.id).where(
        WeeklyReport.user_id == uid, WeeklyReport.week_start == start
    )
    with SessionLocal() as db:
        if db.scalar(existing):
            return "existing"
        data = build_report(db, uid, start)
        db.add(WeeklyReport(user_id=uid, week_start=start, data=data))
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if (
                exc.orig.args[0] == 1062 or "UNIQUE constraint failed" in str(exc.orig)
            ) and db.scalar(existing):
                return "existing"
            raise
    return "created"


def run():
    now = today()
    start = now - timedelta(days=now.weekday() + 7)
    cursor = 0
    summary = dict(created=0, existing=0, failed=0)
    correlation = uuid4().hex
    while True:
        with SessionLocal() as db:
            ids = db.scalars(
                select(User.id).where(User.id > cursor).order_by(User.id).limit(100)
            ).all()
        if not ids:
            return summary
        for uid in ids:
            for attempt in range(3):
                try:
                    summary[snapshot(uid, start)] += 1
                    break
                except Exception as exc:
                    if (
                        isinstance(exc, OperationalError)
                        and exc.orig.args[0] in (1205, 1213)
                        and attempt < 2
                    ):
                        time.sleep(0.05 * 2**attempt)
                        continue
                    logging.error("weekly failure run=%s kind=%s", correlation, type(exc).__name__)
                    summary["failed"] += 1
                    break
        cursor = ids[-1]


if __name__ == "__main__":
    result = run()
    print(result)
    raise SystemExit(int(bool(result["failed"])))
