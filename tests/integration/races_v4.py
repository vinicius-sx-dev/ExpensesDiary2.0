"""Run via V4_RACES_ONLY=1 scripts/run_mvp_e2e.sh against fresh local services."""

import os, time, ssl, io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import httpx
from sqlalchemy import select, func
from PIL import Image, ImageFont, ImageDraw
from app.config import settings
from app.db import SessionLocal, engine
from app.models import Entry, StatementJob, StatementImport
from app.projection import rebuild
from app.schemas import today


def race(fn):
    ready = Barrier(2)

    def call():
        ready.wait(timeout=5)
        return fn()

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(call), pool.submit(call)
        return sorted([a.result(), b.result()], key=lambda r: r.status_code)


def expect(responses, expected):
    got = [r.status_code for r in responses]
    assert got == expected, (responses[0].request.url.path, got)
    return responses[0].json()


def pair(c, url, body, expected):
    return expect(race(lambda: c.post(url, json=body)), expected)


def png():
    image = Image.new("RGB", (950, 320), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 48)
    draw.text((60, 45), "DATA VALOR BRL", font=font, fill="black")
    draw.text((60, 125), "2025-01-05 -12,34", font=font, fill="black")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def scenario(c, i):
    day = str(today())
    mailbox = Path(os.environ["MVP_E2E_MAILBOX"])
    creds = {"email": f"mvp-e2e-{i}@example.com", "password": uuid4().hex}
    assert c.post("/auth/register", json={**creds, "name": "Synthetic", "birth_date": "1990-05-10"}).status_code == 202
    challenge = c.post("/auth/login", json=creds)
    assert challenge.status_code == 200
    auth = pair(
        c,
        "/auth/verify",
        {"challenge_id": challenge.json()["challenge_id"], "code": mailbox.read_text()},
        [200, 401],
    )
    c.headers["Authorization"] = "Bearer " + auth["access_token"]
    uid = c.get("/auth/me").json()["id"]
    path = "/entries"
    base = {
        "kind": "income",
        "category": "salario",
        "request_id": str(uuid4()),
        "amount_cents": 100,
        "on_date": day,
    }
    initial = pair(c, path, base, [201, 201])
    goal = c.post("/goals", json={"title": "Reserva"}).json()
    path = f"/goals/{goal['id']}"

    def change(route, amount):
        return c.post(
            path + route, json=dict(request_id=str(uuid4()), amount_cents=amount, on_date=day)
        )

    expect(race(lambda: change("/contributions", 80)), [201, 409])
    expect(race(lambda: change("/withdrawals", 60)), [201, 409])
    assert [r.status_code for r in race(lambda: c.delete(f"/entries/{initial['id']}"))] == [
        409,
        409,
    ]
    transfer = c.post(
        "/accounts",
        json=dict(request_id=str(uuid4()), label="A", opening_cents=0, opening_date=day),
    ).json()
    move = c.post(
        "/accounts/transfers",
        json=dict(
            request_id=str(uuid4()),
            source_id=None,
            destination_id=transfer["id"],
            amount_cents=5,
            on_date=day,
        ),
    ).json()
    expect(
        race(
            lambda: c.post(
                f"/reversals/transfer/{move['id']}",
                json=dict(request_id=str(uuid4()), on_date=day, reason="test"),
            )
        ),
        [201, 409],
    )
    preview = c.post(
        "/imports/preview?format=csv",
        headers={"Content-Type": "text/csv"},
        content="Data;Valor;Descrição\n01/11/2025;+10,00;Teste\n".encode(),
    ).json()
    pair(c, f"/imports/{preview['id']}/confirm", {"selected": [0]}, [200, 200])
    r = c.post(
        "/imports/preview?format=png&queued=true",
        headers={"Content-Type": "image/png"},
        content=png(),
    )
    assert r.status_code == 202, r.status_code
    with SessionLocal() as db:
        for _ in range(80):
            job = db.scalar(select(StatementJob).where(StatementJob.user_id == uid))
            if job and job.status == "ready":
                break
            db.rollback()
            time.sleep(0.2)
        assert job and job.status == "ready" and job.attempts == 1 and not job.payload
        assert (
            db.scalar(
                select(func.count())
                .select_from(StatementImport)
                .where(StatementImport.user_id == uid)
            )
            == 2
        )
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.user_id == uid)) == 2
        rebuild(db, uid, verify=True)
    assert c.get("/reports/weekly").json()["available_cents"] == 1080
    pair(c, "/auth/refresh", {"refresh_token": auth["refresh_token"]}, [200, 200])
    # After the newest access token is used, the replaced refresh token closes the session.
    latest = c.post("/auth/refresh", json={"refresh_token": auth["refresh_token"]}).json()
    c.headers["Authorization"] = "Bearer " + latest["access_token"]
    assert c.get("/auth/me").status_code == 200
    assert c.post("/auth/refresh", json={"refresh_token": auth["refresh_token"]}).status_code == 401
    assert c.get("/auth/me").status_code == 401
    print(
        i,
        "otp=1 entry=1 fund=1 withdraw=1 rejected_corrections=2 reversal=1 import=1 ocr=1 refresh=1 replay=revoked",
    )


if __name__ == "__main__":
    assert settings.environment == "test" and settings.statement_ocr_enabled
    assert engine.url.host == "127.0.0.1" and engine.url.database.endswith("_test")
    for i in range(20):
        with httpx.Client(
            base_url="https://127.0.0.1:8444",
            timeout=20,
            trust_env=False,
            transport=httpx.HTTPTransport(
                verify=ssl.create_default_context(cafile=os.environ["MVP_E2E_CERT"]),
                local_address=f"127.0.0.{i + 10}",
            ),
            headers={"X-Device-ID": str(uuid4())},
        ) as client:
            scenario(client, i)
