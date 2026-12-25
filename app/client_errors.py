"""App failures reported to our own server. Run daily: python -m app.client_errors.

A report says where the code broke, never who used it: no message, no account, no device, no values.
The server filters again, because an app in the wild can be old or modified.
"""

import hashlib
import re
import time
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.db import SessionLocal
from app.models import ClientError
from app.schemas import Strict
from app.security import limit

router = APIRouter(tags=["Falhas"])
MAX_PLACES = 2000
# "function@file:line:column", the only shape accepted.
FRAME = re.compile(r"^[A-Za-z_$][\w$.<>]{0,59}@(?:bundle|native|[a-z]{2,20}):\d{1,7}:\d{1,7}$")
KNOWN = re.compile(r"^[A-Z][A-Za-z]{2,40}(?:Error|Exception)$|^Error$")


class Report(Strict):
    platform: Literal["android", "ios", "web"]
    app_version: str = Field(pattern=r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")
    name: str = Field(max_length=200)
    screen: Literal["auth", "home", "ledger", "plans", "reports", "advisor", "other"] = "other"
    fatal: bool = False
    frames: list[str] = Field(max_length=20)


@router.post("/client-errors", status_code=204)
def report(payload: Report, request: Request):
    limit("client-error", request.client.host if request.client else "unknown", 10, 3600)
    limit("client-error-global", "all", 2000, 3600)
    name = payload.name if KNOWN.match(payload.name) else "Error"
    frames = [frame for frame in payload.frames if FRAME.match(frame)][:12]
    stack = "\n".join(frames)
    key = hashlib.sha256("|".join([payload.platform, payload.app_version, name, *frames[:5]]).encode()).hexdigest()
    now = int(time.time())
    with SessionLocal() as db:
        row = db.scalar(select(ClientError).where(ClientError.fingerprint == key).with_for_update())
        if row:
            row.times += 1
            row.last_at = now
        elif (db.scalar(select(func.count()).select_from(ClientError)) or 0) < MAX_PLACES:
            db.add(ClientError(fingerprint=key, first_at=now, last_at=now, times=1, app_version=payload.app_version,
                               platform=payload.platform, name=name, screen=payload.screen, stack=stack[:2000]))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # Two phones reported the same new place together; one record is enough.


def summary(rows):
    return "\n\n".join(
        f"{row.name} na tela {row.screen} ({row.platform} {row.app_version}), {row.times}x\n{row.stack or '(sem pilha)'}"
        for row in rows)


def run(send=None):
    """Prints new failures and, when configured, sends them in a single e-mail."""
    with SessionLocal() as db:
        rows = list(db.scalars(select(ClientError).where(ClientError.notified.is_(False))
                               .order_by(ClientError.times.desc()).limit(20)))
        if not rows:
            return 0
        text = summary(rows)
        if settings.error_alert_email:
            if send is None:
                from app.mail import send_text as send
            send(settings.error_alert_email, f"ExpensesDiary: {len(rows)} falha(s) nova(s) no app", text)
        for row in rows:
            row.notified = True
        db.commit()
        print(text)
        return len(rows)


if __name__ == "__main__":
    run()
