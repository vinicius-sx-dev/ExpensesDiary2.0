"""Reconfirm sensitive operations with password and session-bound, single-use email code."""

import hmac
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app import models as m
from app.crypto import seal, unseal
from app.db import get_db
from app.family import release, supervised
from app.mail import send_code
from app.projection import days, state
from app.schemas import Strict, Verify
from app.security import digest, limit, passwords, signed_in

router = APIRouter(prefix="/privacy")


class Change(Strict):
    purpose: Literal["email", "erase", "minor_erase"]
    password: str = Field(min_length=1, max_length=128)
    new_email: EmailStr | None = None
    minor_id: int | None = Field(default=None, gt=0, strict=True)


def locked_owner(db, user, request):
    owner = db.scalar(
        select(m.User)
        .where(m.User.id == user.id)
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    if owner is None or not db.scalar(
        select(m.LoginSession.id)
        .where(
            m.LoginSession.user_id == user.id,
            m.LoginSession.id == request.state.session_id,
            m.LoginSession.revoked.is_(False),
            m.LoginSession.expires_at > int(time.time()),
        )
        .with_for_update()
    ):
        raise HTTPException(401, "Sessão expirada.")
    return owner


@router.post("/challenge", status_code=202)
def challenge(data: Change, request: Request, user=Depends(signed_in), db=Depends(get_db)):
    limit("privacy", str(user.id), 5, 3600)
    if (data.purpose == "email") != (data.new_email is not None) or (data.purpose == "minor_erase") != (data.minor_id is not None):
        raise HTTPException(422, "Confira a operação solicitada.")
    if data.minor_id:
        supervised(db, user.id, data.minor_id)
    if not passwords.verify(data.password, user.password_hash):
        raise HTTPException(403, "Credenciais inválidas.")
    original = user.password_hash
    owner = locked_owner(db, user, request)
    if owner.password_hash != original:
        raise HTTPException(401, "Sessão expirada.")
    target = str(data.new_email).lower() if data.new_email else owner.email
    if data.purpose == "email" and target == owner.email:
        raise HTTPException(422, "Informe um endereço diferente.")
    key = secrets.token_hex(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute(delete(m.PrivacyChallenge).where(m.PrivacyChallenge.user_id == owner.id))
    db.add(
        m.PrivacyChallenge(
            user_id=owner.id,
            id=key,
            session_id=request.state.session_id,
            target=seal(data.minor_id or target, owner.id, "privacy", key),
            purpose=data.purpose,
            code_hash=digest("privacy:" + data.purpose + key + code),
            expires_at=int(time.time()) + 300,
        )
    )
    db.commit()
    try:
        send_code(target, code)
    except Exception:
        db.execute(delete(m.PrivacyChallenge).where(m.PrivacyChallenge.id == key))
        db.commit()
        raise HTTPException(503, "Não foi possível enviar o código.") from None
    return {"challenge_id": key, "expires_in": 300}


def marker(uid):
    return digest(f"erased:v1:{uid}")


def erase(db, uid):
    from app.openfinance.routes import forget

    forget(db, db.scalars(select(m.PluggyItem.id).where(m.PluggyItem.user_id == uid)).all())
    release(db, uid)
    # Explicit order covers restrictive foreign keys and SQLite without cascading.
    for model in (
        m.PrivacyChallenge,
        m.BankConsent,
        m.UserProfile,
        m.PushDevice,
        m.LoginSession,
        m.LoginChallenge,
        m.PasswordReset,
        m.StatementJob,
        m.StatementImport,
        m.StatementReceipt,
        m.ExternalStatementReceipt,
        m.PluggyReceipt,
        m.Advice,
        m.AdvisorSettings,
        m.Notification,
        m.WeeklyReport,
        m.Budget,
        m.TransferImportLink,
        m.Revision,
        m.Reversal,
        m.PurchaseRefund,
        m.AccountTransfer,
        m.GoalWithdrawal,
        m.Contribution,
        m.Goal,
        m.Entry,
        m.AccountRevision,
        m.FinancialAccount,
    ):
        db.execute(delete(model).where(model.user_id == uid))
    db.execute(delete(m.GuardianLink).where(m.GuardianLink.minor_id == uid))
    db.execute(delete(m.GuardianInvite).where(m.GuardianInvite.minor_id == uid))
    for table in (days, state):
        db.execute(delete(table).where(table.c.user_id == uid))
    db.execute(delete(m.User).where(m.User.id == uid))
    db.merge(m.Erasure(marker=marker(uid), occurred_at=int(time.time())))


@router.post("/confirm", status_code=204)
def confirm(data: Verify, request: Request, user=Depends(signed_in), db=Depends(get_db)):
    owner = locked_owner(db, user, request)
    action = db.get(m.PrivacyChallenge, owner.id, with_for_update=True)
    error = HTTPException(422, "Código inválido ou expirado.")
    if (
        not action
        or action.id != data.challenge_id
        or action.session_id != request.state.session_id
        or action.expires_at <= int(time.time())
        or action.attempts >= 5
    ):
        raise error
    if not hmac.compare_digest(
        action.code_hash, digest("privacy:" + action.purpose + action.id + data.code)
    ):
        action.attempts += 1
        db.commit()
        raise error
    if action.purpose == "erase":
        erase(db, owner.id)
    elif action.purpose == "minor_erase":
        minor_id = unseal(action.target, owner.id, "privacy", action.id)
        supervised(db, owner.id, minor_id, lock=True)
        db.delete(action)
        erase(db, minor_id)
    elif action.purpose == "email":
        owner.email = unseal(action.target, owner.id, "privacy", action.id)
        db.delete(action)
        with db.no_autoflush:
            for model in (m.LoginChallenge, m.PasswordReset, m.PushDevice):
                db.execute(delete(model).where(model.user_id == owner.id))
            db.execute(
                update(m.LoginSession)
                .where(m.LoginSession.user_id == owner.id)
                .values(revoked=True)
            )
    else:
        raise error
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Alteração indisponível.") from None
