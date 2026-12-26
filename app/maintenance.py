"""Run daily: python -m app.maintenance. Retain finance records; expire auth metadata only."""

import time

from sqlalchemy import delete, inspect, select

from app.db import SessionLocal
from app.models import (
    Advice,
    BankConsent,
    ClientError,
    GuardianInvite,
    LoginChallenge,
    LoginSession,
    Notification,
    PasswordReset,
    PendingRegistration,
    PrivacyChallenge,
    RateBucket,
    SecurityEvent,
    StatementImport,
    StatementJob,
)


def run():
    from app.family import purge

    purge()
    now = int(time.time())
    rules = [(m, m.expires_at < now - 86400) for m in (RateBucket, LoginChallenge, LoginSession)]
    rules.extend((m, m.expires_at <= now) for m in (PendingRegistration, PasswordReset, PrivacyChallenge))
    rules.extend(
        [
            (StatementJob, (StatementJob.expires_at <= now) & (StatementJob.lease_until <= now)),
            (
                StatementImport,
                (StatementImport.status == "pending") & (StatementImport.expires_at <= now),
            ),
            (Advice, Advice.created_at < now - 90 * 86400),
            (BankConsent, BankConsent.accepted_at < now - 86400),
            (GuardianInvite, GuardianInvite.expires_at < now),
            (SecurityEvent, SecurityEvent.hour < now // 3600 - 90 * 24),
            (ClientError, ClientError.last_at < now - 90 * 86400),
            (Notification, Notification.due_at < now - 90 * 86400),
        ]
    )
    for model, expired in rules:
        (key,) = inspect(model).primary_key
        while True:
            with SessionLocal.begin() as db:
                ids = db.scalars(
                    select(key).where(expired).order_by(key).limit(250).with_for_update()
                ).all()
                if not ids:
                    break
                db.execute(delete(model).where(key.in_(ids), expired))


if __name__ == "__main__":
    run()
