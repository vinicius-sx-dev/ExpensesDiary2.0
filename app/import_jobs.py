"""Leased database queue for explicit image imports."""
import secrets
import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update

from app.balance import lock_wallet
from app.crypto import cipher
from app.db import SessionLocal
from app.models import StatementJob
from app.security import limit

MAX_ATTEMPTS = 2
ACTIVE = ("queued", "extracting")


def job_info(row):
    return {"job_id": row.id, "status": row.status, "expires_at": row.expires_at,
            "preview_id": row.preview_id, "error_code": row.error_code}


def enqueue(data, fmt, uid, digest):
    limit("ocr-queue-global", "all", 24, 3600)
    now = int(time.time())
    with SessionLocal() as db:
        lock_wallet(db, uid)
        job = db.scalar(select(StatementJob).where(
            StatementJob.user_id == uid, StatementJob.fingerprint == digest,
        ).with_for_update())
        if job is not None and job.expires_at > now and job.status != "cancelled":
            return job_info(job)
        pending = db.scalar(select(func.count()).select_from(StatementJob).where(
            StatementJob.user_id == uid, StatementJob.status.in_(ACTIVE), StatementJob.expires_at > now,
        ))
        if pending >= 2:
            raise HTTPException(429, "Você tem duas imagens em processamento.", headers={"Retry-After": "15"})
        if job is None:
            job = StatementJob(id=str(uuid4()), user_id=uid, fingerprint=digest, format=fmt)
            db.add(job)
        job.format, job.payload = fmt, cipher().encrypt(data)
        job.status, job.expires_at = "queued", now + 3600
        job.error_code = job.preview_id = job.lease_token = None
        job.attempts = job.lease_until = 0
        db.commit()
        return job_info(job)


def clear_job(job, status, error_code=None):
    job.status, job.error_code = status, error_code
    job.payload, job.lease_token, job.lease_until = b"", None, 0


def claim_job():
    now = int(time.time())
    with SessionLocal() as db:
        db.execute(update(StatementJob).where(
            StatementJob.status == "extracting", StatementJob.attempts >= MAX_ATTEMPTS,
            StatementJob.lease_until <= now,
        ).values(status="failed", error_code="processing_timeout", payload=b"", lease_token=None, lease_until=0))
        job = db.scalar(select(StatementJob).where(
            StatementJob.expires_at > now, StatementJob.attempts < MAX_ATTEMPTS,
            or_(StatementJob.status == "queued",
                (StatementJob.status == "extracting") & (StatementJob.lease_until <= now)),
        ).order_by(StatementJob.expires_at, StatementJob.id).limit(1).with_for_update(skip_locked=True))
        if job is None:
            db.commit()
            return None
        job.attempts += 1
        job.status, job.lease_until, job.lease_token = "extracting", now + 45, secrets.token_hex(16)
        db.commit()
        return job


def matching_lease(db, uid, job_id, token):
    job = db.scalar(select(StatementJob).where(
        StatementJob.id == job_id, StatementJob.user_id == uid, StatementJob.status == "extracting",
        StatementJob.lease_token == token, StatementJob.lease_until > int(time.time()),
        StatementJob.expires_at > int(time.time()),
    ).with_for_update())
    return job


def finish_failed(job, error_code, retryable):
    with SessionLocal() as db:
        current = matching_lease(db, job.user_id, job.id, job.lease_token)
        if current is None:
            return
        if retryable and current.attempts < MAX_ATTEMPTS:
            # Leave the short lease in place to provide backoff and allow that lease to expire.
            current.error_code = error_code
        else:
            clear_job(current, "failed", error_code)
        db.commit()
