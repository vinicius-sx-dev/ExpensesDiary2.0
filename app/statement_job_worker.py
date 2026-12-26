"""Reads the queued photos. Run beside the API: python -m app.statement_job_worker [--once]."""
import argparse
import logging
import secrets
import time

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.crypto import cipher
from app.db import SessionLocal
from app.import_jobs import claim_job, finish_failed
from app.models import StatementJob, WorkerPulse
from app.statement_imports import acquire_slot, fingerprint, release_slot, store_preview

logger = logging.getLogger("expenses_diary.statement_job")
SAFE_CODES = {"ocr_review_unavailable", "worker_unavailable", "processing_timeout"}


def run_once():
    with SessionLocal() as db:
        db.execute(delete(StatementJob).where(StatementJob.expires_at <= int(time.time()), StatementJob.lease_until <= int(time.time())))
        db.commit()
        if not settings.statement_ocr_enabled:
            return False
        # An idle worker must not reserve a parser while the foreground queue is busy.
        if db.scalar(select(StatementJob.id).where(or_(StatementJob.status=="queued",
            (StatementJob.status=="extracting") & (StatementJob.lease_until<=int(time.time())))).limit(1)) is None:
            return False
    try:
        token = acquire_slot()
    except HTTPException:
        return False
    try:
        job = claim_job()
        if job is None:
            return False
        try:
            data = cipher().decrypt(job.payload, ttl=3600)
            if fingerprint(data, job.user_id) != job.fingerprint:
                raise InvalidToken()
            store_preview(data, job.format, job.user_id, job_lease=(job.id, job.lease_token))
        except InvalidToken:
            finish_failed(job, "worker_unavailable", retryable=False)
        except HTTPException as exc:
            code = (exc.headers or {}).get("X-Error-Code")
            finish_failed(job, code if code in SAFE_CODES else "ocr_review_unavailable",
                          retryable=exc.status_code in {503, 504})
        return True
    finally:
        release_slot(token)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    instance = secrets.token_hex(16)
    while True:
        try:
            with SessionLocal.begin() as db:
                now = int(time.time())
                db.merge(WorkerPulse(instance=instance,seen_at=now))
                db.execute(delete(WorkerPulse).where(WorkerPulse.seen_at < now-3600))
            worked = run_once()
        except SQLAlchemyError as exc:
            logger.warning("Statement job database error type=%s", type(exc).__name__)
            if args.once:
                raise SystemExit(1)
            worked = False
        if args.once:
            return
        if not worked:
            time.sleep(3)


if __name__ == "__main__":
    main()
