"""Exercise production adapters on an empty local migrated test DB and local Redis."""

import io, sys, subprocess, time
from uuid import uuid4
from concurrent.futures import ProcessPoolExecutor
from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select, func
from app.config import settings
from app.db import SessionLocal, engine
from app.models import User, StatementJob, StatementImport
from app.quotas import admit, redis_client
from app.import_jobs import enqueue
from app.statement_imports import fingerprint


def charge(arg):
    backend, scope = arg
    settings.rate_backend = backend
    try:
        admit([(scope, "all", 3, 3600), (scope, uuid4().hex, 1, 3600)])
        return 1
    except HTTPException as exc:
        assert exc.status_code == 429 and int(exc.headers["Retry-After"]) > 0
        return 0


def test_limits():
    for backend in ("sql", "redis"):
        settings.rate_backend = backend
        with ProcessPoolExecutor(4) as pool:
            for trial in range(20):
                accepted = sum(pool.map(charge, [(backend, uuid4().hex)] * 12))
                print(backend, trial, accepted)
                assert accepted == 3
        scope = uuid4().hex
        admit([(scope, "global", 1, 3600)])
        try:
            admit([(scope, "person", 1, 3600), (scope, "global", 1, 3600)])
        except HTTPException as exc:
            assert exc.status_code == 429
        else:
            raise AssertionError
        admit([(scope, "person", 1, 3600)])
        print(backend, "rollback ok")
    client = redis_client(settings.redis_url)
    keys = list(client.scan_iter("ed:{test}:*"))
    assert keys and all(client.ttl(key) >= 0 for key in keys)
    settings.redis_url = "redis://127.0.0.1:1"
    try:
        admit([("offline", "test", 1, 60)])
    except HTTPException as exc:
        assert exc.status_code == 503
        print("offline closed")
    else:
        raise AssertionError


def workers():
    with SessionLocal.begin() as db:
        for i in range(2):
            db.add(User(name="test", email=f"{uuid4().hex}@example.invalid", password_hash="!"))
    with SessionLocal() as db:
        ids = db.scalars(select(User.id).order_by(User.id.desc()).limit(2)).all()
    image = Image.new("RGB", (950, 320), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 48)
    draw.text((60, 45), "DATA VALOR BRL", font=font, fill="black")
    draw.text((60, 125), "2025-01-05 -12,34", font=font, fill="black")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    raw = buf.getvalue()
    for uid in ids:
        enqueue(raw, "png", uid, fingerprint(raw, uid))
    processes = [
        subprocess.Popen([sys.executable, "-m", "app.statement_job_worker", "--once"]) for _ in ids
    ]
    assert [p.wait(timeout=45) for p in processes] == [0, 0]
    with SessionLocal() as db:
        jobs = db.scalars(select(StatementJob).where(StatementJob.user_id.in_(ids))).all()
        print("workers", [(j.status, j.attempts, len(j.payload)) for j in jobs])
        assert len(jobs) == 2 and all(
            j.status == "ready" and j.attempts == 1 and not j.payload for j in jobs
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(StatementImport)
                .where(StatementImport.user_id.in_(ids))
            )
            == 2
        )


if __name__ == "__main__":
    assert engine.url.host == "127.0.0.1" and engine.url.database.endswith("_test")
    assert settings.environment == "test" and settings.redis_url.startswith("redis://127.0.0.1:")
    test_limits()
    settings.redis_url = __import__("os").environ["REDIS_URL"]
    workers()
