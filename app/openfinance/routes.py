"""Bank connections. The owner only sees friendly state, never provider payloads."""

import hashlib
import hmac
import json
import re
import time
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.accounts import label, owned_account
from app.balance import lock_wallet
from app.config import settings
from app.db import get_db
from app.models import (
    BankConsent,
    Entry,
    FinancialAccount,
    PluggyAccount,
    PluggyEvent,
    PluggyItem,
    PluggyRevocation,
    PluggyTransaction,
)
from app.openfinance.client import PluggyError, client, configured, identifier
from app.openfinance.sync import ACTIONS, resolve, revoke_pending, sync_item
from app.schemas import Strict
from app.security import bank_user, current_user, digest, limit

router = APIRouter(prefix="/openfinance", tags=["Open Finance"])
EVENTS = {"item/created", "item/updated", "item/error", "item/deleted", "item/waiting_user_input", "item/waiting_user_action",
          "item/login_succeeded", "transactions/created", "transactions/updated", "transactions/deleted"}
MESSAGES = {
    "credentials": "A conexão bancária está em manutenção. Tente mais tarde.",
    "not_found": "Conexão não encontrada no provedor.",
}


def reference(uid):
    """Stable opaque identifier: the provider never receives the internal id or e-mail."""
    return digest(f"pluggy-owner:v1:{uid}")


def enabled(user=Depends(current_user)):  # Strangers learn nothing about the configuration.
    if not configured():
        raise HTTPException(503, "A conexão com bancos ainda não está disponível.",
                            headers={"X-Error-Code": "openfinance_disabled"})


def translate_error(exc):
    return HTTPException(404 if exc.code == "not_found" else 503,
                         MESSAGES.get(exc.code, "O serviço bancário não respondeu. Tente novamente."),
                         headers={"X-Error-Code": "openfinance_" + exc.code})


@router.get("/status")
def status(user=Depends(current_user)):
    return {"enabled": configured(), "allowed": user.bank_allowed, "sandbox": settings.pluggy_sandbox and settings.environment != "production"}


class ConnectInput(Strict):
    accepted: Literal[True]
    item_id: str | None = Field(default=None, max_length=36)
    return_to: Literal["app", "web"] = "app"


@router.post("/connect-token", dependencies=[Depends(enabled)])
def connect_token(payload: ConnectInput, user=Depends(bank_user), db=Depends(get_db)):
    limit("openfinance-token", str(user.id), 10, 3600)
    if payload.item_id is not None:
        owned_item(db, user.id, payload.item_id)
    elif db.scalar(select(func.count()).select_from(PluggyItem).where(PluggyItem.user_id == user.id)) >= 10:
        raise HTTPException(409, "Limite de 10 conexões atingido.")
    uid = user.id
    db.merge(BankConsent(reference=reference(uid), user_id=uid, accepted_at=int(time.time())))
    db.commit()
    try:
        return {"token": client.connect_token(reference(uid), payload.item_id, payload.return_to),
                "sandbox": settings.pluggy_sandbox and settings.environment != "production"}
    except PluggyError as exc:
        raise translate_error(exc) from None


def owned_item(db, uid, item_id, lock=False):
    query = select(PluggyItem).where(PluggyItem.id == item_id, PluggyItem.user_id == uid)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Conexão não encontrada.")
    return row


class ItemInput(Strict):
    item_id: str = Field(max_length=36)


@router.post("/items", status_code=202, dependencies=[Depends(enabled)])
def register(payload: ItemInput, tasks: BackgroundTasks, user=Depends(bank_user), db=Depends(get_db)):
    limit("openfinance-register", str(user.id), 20, 3600)
    uid = user.id
    db.rollback()
    try:
        item_id = identifier(payload.item_id)
        remote = client.item(item_id)
    except PluggyError as exc:
        raise translate_error(exc) from None
    # The provider, not the app, says who opened this connection.
    if not hmac.compare_digest(str(remote.get("clientUserId") or ""), reference(uid)):
        raise HTTPException(404, "Conexão não encontrada.")
    if not adopt(db, uid, item_id, remote):
        raise HTTPException(409, "Conexão em processamento. Tente novamente.")
    tasks.add_task(sync_item, item_id)
    return {"id": item_id, "status": "syncing"}


def adopt(db, uid, item_id, remote):
    """Links a connection already proved to belong to this person."""
    now = int(time.time())
    row = db.get(PluggyItem, item_id, with_for_update=True)
    if row is None:
        row = PluggyItem(id=item_id, user_id=uid, status=str(remote.get("status") or "UPDATING")[:24], created_at=now)
        row.data = {"bank": str((remote.get("connector") or {}).get("name") or "Banco")[:60], "consented_at": now}
        db.add(row)
    elif row.user_id != uid:
        raise HTTPException(404, "Conexão não encontrada.")
    row.requested_at, row.failures = now, 0
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def recover(item_id, owner):
    """The phone may close the app while the bank is open. The signed notice still finds its owner."""
    from app.db import SessionLocal
    from app.models import GuardianLink, UserProfile

    if not isinstance(owner, str) or len(owner) != 64:
        return False
    with SessionLocal() as db:
        consent = db.get(BankConsent, owner)
        if consent is None or consent.accepted_at < time.time() - 3600 or db.get(PluggyItem, item_id):
            return False
        uid = consent.user_id
        from app.family import is_minor

        if is_minor(db.get(UserProfile, uid)) and not db.scalar(select(GuardianLink.id).where(
                GuardianLink.minor_id == uid, GuardianLink.bank_allowed.is_(True), GuardianLink.paused.is_(False))):
            return False
        db.rollback()
        try:
            remote = client.item(item_id)
        except PluggyError:
            return False
        return hmac.compare_digest(str(remote.get("clientUserId") or ""), reference(uid)) and adopt(db, uid, item_id, remote)


@router.get("/items")
def items(user=Depends(current_user), db=Depends(get_db)):
    reviews = dict(db.execute(select(PluggyAccount.item_id, func.count()).join(
        PluggyTransaction, PluggyTransaction.pluggy_account_id == PluggyAccount.id).where(
        PluggyTransaction.user_id == user.id, PluggyTransaction.status == "review").group_by(PluggyAccount.item_id)).all())
    result, now = [], int(time.time())
    for row in db.scalars(select(PluggyItem).where(PluggyItem.user_id == user.id).order_by(PluggyItem.created_at)):
        data = row.data
        accounts = db.scalars(select(PluggyAccount).where(PluggyAccount.item_id == row.id)).all()
        revoked = data.get("execution") in {"USER_AUTHORIZATION_EXPIRED", "USER_AUTHORIZATION_REVOKED", "USER_AUTHORIZATION_NOT_GRANTED"}
        state = ("reconnect" if row.status in {"LOGIN_ERROR", "DELETED"} or revoked
                 else "action" if row.status in {"WAITING_USER_INPUT", "WAITING_USER_ACTION"}
                 else "syncing" if row.lease_until > now or row.status in {"UPDATING", "MERGING"} or not row.synced_at and not row.failures
                 else "error" if row.failures else "ok")
        if any(a.account_id is None for a in accounts):
            state = "choose_account"
        result.append({
            "id": row.id, "bank": data.get("bank"), "state": state, "synced_at": row.synced_at or None,
            "consent_expires_at": data.get("consent_expires_at"), "reviews": int(reviews.get(row.id, 0)),
            "loans": data.get("loans", []),
            "accounts": [{"id": a.id, "type": a.type, "balance_cents": a.balance_cents, "account_id": a.account_id}
                         for a in accounts]})
    return result


@router.post("/items/{item_id}/sync", status_code=202, dependencies=[Depends(enabled)])
def refresh(item_id: str, tasks: BackgroundTasks, user=Depends(bank_user), db=Depends(get_db)):
    limit("openfinance-sync", str(user.id), 12, 3600)
    row = owned_item(db, user.id, item_id, lock=True)
    row.requested_at, row.failures = int(time.time()), 0
    db.commit()
    tasks.add_task(sync_item, item_id)
    return {"status": "syncing"}


@router.delete("/items/{item_id}", status_code=204)
def disconnect(item_id: str, tasks: BackgroundTasks, user=Depends(current_user), db=Depends(get_db)):
    """Stops the consent. The diary keeps what was already recorded."""
    uid = user.id
    lock_wallet(db, uid)
    row = owned_item(db, uid, item_id, lock=True)
    forget(db, [row.id])
    db.commit()
    if configured():
        tasks.add_task(revoke_pending)


def forget(db, item_ids):
    now = int(time.time())
    for item_id in item_ids:
        db.merge(PluggyRevocation(item_id=item_id, created_at=now, attempts=0))
        accounts = select(PluggyAccount.id).where(PluggyAccount.item_id == item_id)
        db.execute(delete(PluggyTransaction).where(PluggyTransaction.pluggy_account_id.in_(accounts)))
        db.execute(delete(PluggyAccount).where(PluggyAccount.item_id == item_id))
        db.execute(delete(PluggyEvent).where(PluggyEvent.item_id == item_id))
        db.execute(delete(PluggyItem).where(PluggyItem.id == item_id))


class AccountChoice(Strict):
    account_id: int | None = Field(default=None, gt=0, strict=True)


@router.put("/accounts/{pluggy_account_id}", status_code=202, dependencies=[Depends(enabled)])
def choose_account(pluggy_account_id: str, payload: AccountChoice, tasks: BackgroundTasks,
                   user=Depends(current_user), db=Depends(get_db)):
    """None creates a new diary account; a number continues an existing one."""
    uid = user.id
    lock_wallet(db, uid)
    row = db.scalar(select(PluggyAccount).where(PluggyAccount.id == pluggy_account_id, PluggyAccount.user_id == uid).with_for_update())
    if row is None:
        raise HTTPException(404, "Conta não encontrada.")
    if row.account_id is not None:
        raise HTTPException(409, "Esta conta já foi vinculada.")
    if payload.account_id is None:
        row.created = True
    else:
        owned_account(db, uid, payload.account_id, active=True)
        if db.scalar(select(PluggyAccount.id).where(PluggyAccount.account_id == payload.account_id)):
            raise HTTPException(409, "Esta conta do diário já está ligada a outro banco.")
        row.account_id = payload.account_id
    item = db.get(PluggyItem, row.item_id)
    item.requested_at, item.synced_at = int(time.time()), 0  # Read the whole history again.
    db.commit()
    tasks.add_task(sync_item, item.id)
    return {"status": "syncing"}


@router.get("/reviews")
def reviews(user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(PluggyTransaction).where(
        PluggyTransaction.user_id == user.id, PluggyTransaction.status == "review").order_by(PluggyTransaction.id).limit(100)).all()
    names = {a.id: a.account_id for a in db.scalars(select(PluggyAccount).where(PluggyAccount.user_id == user.id))}
    labels = {a.id: label(a) for a in db.scalars(select(FinancialAccount).where(FinancialAccount.user_id == user.id))}
    result = []
    for row in rows:
        data = row.data
        candidate = db.scalar(select(Entry).where(Entry.id == data.get("candidate"), Entry.user_id == user.id)) if data.get("candidate") else None
        result.append({
            "id": row.id, "reason": data["reason"], "on_date": data["on_date"], "amount_cents": data["amount_cents"],
            "kind": data["kind"], "merchant": data.get("merchant") or None,
            "account": labels.get(names.get(row.pluggy_account_id)), "actions": sorted(ACTIONS[data["reason"]]),
            "candidate": {"on_date": candidate.on_date, "category": candidate.category,
                          "description": candidate.description} if candidate else None})
    return sorted(result, key=lambda r: r["on_date"], reverse=True)


class ReviewAnswer(Strict):
    action: Literal["same", "separate", "transfer", "regular", "ignore", "accept", "keep", "delete"]


@router.post("/reviews/{transaction_id}", status_code=204)
def answer_review(transaction_id: str, payload: ReviewAnswer, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = db.scalar(select(PluggyTransaction).where(
        PluggyTransaction.id == transaction_id, PluggyTransaction.user_id == user.id,
        PluggyTransaction.status == "review").with_for_update())
    if row is None:
        raise HTTPException(404, "Dúvida não encontrada.")
    resolve(db, user.id, row, payload.action)
    db.commit()


HEADER = re.compile(r"^(0|[1-9][0-9]{0,11})$")


def valid_signature(header, body, now):
    """t=<seconds>,v1=<hex HMAC-SHA256 of "t.body">, five minutes of tolerance."""
    parts: dict[str, str] = {}
    for part in header.split(","):
        key, separator, value = part.strip().partition("=")
        if not separator or key in parts:
            return False
        parts[key] = value
    stamp, given = parts.get("t", ""), parts.get("v1", "")
    if not HEADER.match(stamp) or not re.fullmatch(r"[0-9a-fA-F]{64}", given) or abs(now - int(stamp)) > 300:
        return False
    return any(hmac.compare_digest(
        hmac.new(secret.strip().encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest(), given.lower())
        for secret in settings.pluggy_webhook_secret.split(",") if secret.strip())


@router.post("/webhook", status_code=202, include_in_schema=False)
async def webhook(request: Request, tasks: BackgroundTasks):
    from starlette.concurrency import run_in_threadpool

    if not configured() or not settings.pluggy_webhook_secret:
        raise HTTPException(503, "Indisponível")
    body = await request.body()
    if not valid_signature(request.headers.get("x-pluggy-signature", ""), body, int(time.time())):
        raise HTTPException(401, "Assinatura inválida")
    try:
        event = json.loads(body)
        kind, item_id = event["event"], event.get("itemId") or event.get("id")
        key = str(event.get("eventId") or event["id"])[:64]
        ids = [identifier(i) for i in event.get("transactionIds") or []][:5000]
    except (ValueError, KeyError, TypeError, AttributeError, PluggyError):
        raise HTTPException(400, "Evento inválido") from None
    if kind in EVENTS and isinstance(item_id, str):
        try:
            item_id = identifier(item_id)
        except PluggyError:
            raise HTTPException(400, "Evento inválido") from None
        if kind.startswith("item/") and kind != "item/deleted":
            await run_in_threadpool(recover, item_id, event.get("clientUserId"))
        if await run_in_threadpool(record, key, kind, item_id, ids):
            tasks.add_task(sync_item, item_id)
    return {"received": True}


def record(key, kind, item_id, ids):
    from app.db import SessionLocal

    with SessionLocal() as db:
        item = db.get(PluggyItem, item_id, with_for_update=True)
        if item is None or db.get(PluggyEvent, key) is not None:
            return False
        db.add(PluggyEvent(id=key, item_id=item_id, kind=kind, ids=ids, received_at=int(time.time())))
        item.requested_at, item.failures = int(time.time()), 0
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return False
    return True
