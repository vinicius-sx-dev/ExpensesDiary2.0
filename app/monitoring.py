"""Per-process telemetry. Routes are templates, never client paths or query strings."""

import json
import logging
import secrets
import time
from contextvars import ContextVar

from fastapi import APIRouter, HTTPException, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import event, func, select, text

from app.config import settings
from app.db import SessionLocal, engine
from app.models import StatementJob, User, WorkerPulse
from app.projection import state
from app.quotas import redis_client

router = APIRouter()
SCHEMA = "023_planning"  # Kept equal to the last migration by a test.
registry = CollectorRegistry()
logger = logging.getLogger("expenses_diary.operations")
trace = ContextVar("request_trace", default="")
http = Histogram("ed_http_seconds", "Request latency", ["route", "status"], registry=registry)
sql = Histogram("ed_sql_seconds", "SQL duration", ["locking"], registry=registry)
errors = Counter("ed_db_errors", "Database errors", ["reason"], registry=registry)
pool = Gauge("ed_pool_checked_out", "Connections in use", registry=registry)
queue = Gauge("ed_queue", "Document jobs", ["status"], registry=registry)
workers = Gauge("ed_workers", "Active OCR worker processes", registry=registry)
external = Histogram(
    "ed_external_seconds", "Remote service latency", ["service"], registry=registry
)


@event.listens_for(engine, "before_cursor_execute")
def start_sql(conn, cursor, statement, parameters, context, many):
    context.ed_start = time.monotonic()


@event.listens_for(engine, "after_cursor_execute")
def stop_sql(conn, cursor, statement, parameters, context, many):
    sql.labels("yes" if "FOR UPDATE" in statement.upper() else "no").observe(
        time.monotonic() - context.ed_start
    )


@event.listens_for(engine, "handle_error")
def db_failure(context):
    code = next(iter(getattr(context.original_exception, "args", ())), None)
    errors.labels("deadlock" if code == 1213 else "lock_timeout" if code == 1205 else "other").inc()


async def observe(request, call_next):
    key = secrets.token_hex(16)
    token = trace.set(key)
    start = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = key
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "<unmatched>")
        elapsed = time.monotonic() - start
        http.labels(route, str(status)).observe(elapsed)
        if status >= 400 or secrets.randbelow(100) < settings.trace_sample_percent:
            logger.info(
                json.dumps(
                    dict(trace_id=key, route=route, status=status, ms=round(elapsed * 1000, 1))
                )
            )
        trace.reset(token)


def active_workers(db):
    return db.scalar(
        select(func.count())
        .select_from(WorkerPulse)
        .where(WorkerPulse.seen_at >= int(time.time()) - 60)
    )


@router.get("/health/live")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
def ready():
    if settings.rate_backend == "redis":
        try:
            redis_client(settings.redis_url).ping()
        except Exception:
            raise HTTPException(503, "Dependência indisponível.") from None
    with SessionLocal() as db:
        if db.scalar(text("SELECT version_num FROM alembic_version")) != SCHEMA:
            raise HTTPException(503, "Migração pendente.")
        if (
            db.scalar(
                select(User.id)
                .outerjoin(state, state.c.user_id == User.id)
                .where(state.c.version.is_(None) | (state.c.version != 1))
                .limit(1)
            )
            is not None
        ):
            raise HTTPException(503, "Reconciliação pendente.")
    return {"status": "ok"}


@router.get("/health/worker")
def worker_health():
    if not settings.statement_ocr_enabled:
        return {"status": "disabled"}
    with SessionLocal() as db:
        if not active_workers(db):
            raise HTTPException(503, "Worker indisponível.")
    return {"status": "ok"}


@router.get("/internal/metrics", include_in_schema=False)
def metrics(request: Request):
    auth = request.headers.get("authorization", "").encode()
    if not settings.metrics_token or not secrets.compare_digest(
        auth, ("Bearer " + settings.metrics_token).encode()
    ):
        raise HTTPException(404)
    with SessionLocal() as db:
        workers.set(active_workers(db))
        counts = {
            status: count
            for status, count in db.execute(
                select(StatementJob.status, func.count()).group_by(StatementJob.status)
            )
        }
        for status in ["queued", "extracting", "failed", "ready", "cancelled"]:
            queue.labels(status).set(counts.get(status, 0))
    pool.set(getattr(engine.pool, "checkedout", lambda: 0)())
    return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})
