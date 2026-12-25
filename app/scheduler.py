"""One process for everything that runs by itself: python -m app.scheduler

Replaces separate cron entries. Each job runs in its own thread, never twice at the same time, even with
two schedulers. A job that fails is tried again and, if it keeps failing, the owner receives an e-mail.
"""

import logging
import signal
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import backup, client_errors, guard, maintenance, news, weekly_job
from app.advisor import notifications
from app.db import SessionLocal
from app.models import JobRun
from app.openfinance import worker as openfinance

logger = logging.getLogger("expenses_diary.scheduler")
ZONE = ZoneInfo("America/Sao_Paulo")
STUCK = 2 * 3600


def every(seconds):
    return lambda last, now: now - last >= seconds


def daily(hour, minute=0, weekday=None):
    """Once per day after this time, also when the server was off at the exact moment."""
    def due(last, now):
        local = datetime.fromtimestamp(now, ZONE)
        mark = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return (weekday is None or local.weekday() == weekday) and local >= mark and last < mark.timestamp()
    return due


JOBS = {
    "openfinance": (every(30), openfinance.run_once),
    "security_alerts": (every(300), guard.alerts),
    "notifications": (every(900), notifications.run),
    "news": (every(3600), news.run),
    "backup": (daily(3, 10), backup.run),
    "maintenance": (daily(4), maintenance.run),
    "client_errors": (daily(8), client_errors.run),
    "weekly_report": (daily(5, weekday=0), weekly_job.run),
}
_running: set[str] = set()


def claim(name, due, now):
    """The database decides who runs it."""
    with SessionLocal() as db:
        row = db.get(JobRun, name)
        if row is None:
            db.add(JobRun(name=name, started_at=0, finished_at=0, error="", notified=False))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
            row = db.get(JobRun, name)
        busy = row.started_at > row.finished_at and now - row.started_at < STUCK
        # A failed daily job is tried again after 30 minutes.
        last = row.started_at if not row.error else max(0, row.started_at - 86400) if now - row.started_at >= 1800 else now
        if busy or not due(last, now):
            return False
        won = db.execute(update(JobRun).where(JobRun.name == name, JobRun.started_at == row.started_at).values(started_at=now))
        db.commit()
        return won.rowcount == 1


def execute(name, work):
    error = ""
    try:
        work()
    except Exception as exc:  # The next jobs must go on.
        error = type(exc).__name__[:60]
        logger.error("Job failed name=%s type=%s", name, error)
    finally:
        with SessionLocal() as db:
            values = {"finished_at": max(int(time.time()), 1), "error": error}
            db.execute(update(JobRun).where(JobRun.name == name).values(**values, **({} if error else {"notified": False})))
            db.commit()
        _running.discard(name)


def warn(send=None):
    """A backup that stopped is noticed the same day, not on the day it is needed."""
    if not guard.recipient():
        return 0
    with SessionLocal() as db:
        rows = list(db.scalars(select(JobRun).where(JobRun.error != "", JobRun.notified.is_(False), JobRun.name != "openfinance")))
        if rows:
            if send is None:
                from app.mail import send_text as send
            send(guard.recipient(), "Caderneta: tarefa automática com falha", "\n".join(
                f"- {row.name}: {row.error}" for row in rows) + "\n\nVeja o log do serviço caderneta-scheduler.")
            for row in rows:
                row.notified = True
            db.commit()
        return len(rows)


def tick(now=None, start=None):
    now = int(now or time.time())
    begun = []
    for name, (due, work) in JOBS.items():
        if name not in _running and claim(name, due, now):
            _running.add(name)
            begun.append(name)
            if start:
                start(name, work)
            else:
                threading.Thread(target=execute, args=(name, work), daemon=True, name=name).start()
    return begun


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    while not stop.wait(10):
        try:
            tick()
            warn()
        except SQLAlchemyError as exc:
            logger.warning("Scheduler database error type=%s", type(exc).__name__)
        except Exception as exc:
            logger.error("Scheduler error type=%s", type(exc).__name__)


if __name__ == "__main__":
    main()
