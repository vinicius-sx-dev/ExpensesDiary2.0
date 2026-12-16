"""Account balances derived from the ledger, openings and paired internal transfers."""
import time
from collections import defaultdict
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import case, func, select

from app.balance import lock_wallet, protect_funding_changes
from app.crypto import seal, unseal
from app.db import get_db
from app.models import (
    AccountRevision,
    AccountTransfer,
    Contribution,
    Entry,
    FinancialAccount,
    GoalWithdrawal,
    Reversal,
    TransferImportLink,
)
from app.refunds import credits
from app.schemas import Money, Strict, today
from app.security import current_user

router = APIRouter(prefix="/accounts", tags=["Contas"])


class AccountInput(Strict):
    request_id: UUID
    label: str = Field(min_length=1, max_length=80)
    opening_date: date
    opening_cents: int = Field(strict=True, ge=-10_000_000_000, le=10_000_000_000)


class AccountUpdate(AccountInput):
    version: int = Field(strict=True, ge=0)
    archived: bool = Field(strict=True)


class TransferInput(Strict):
    request_id: UUID
    source_id: int | None = Field(gt=0, strict=True)
    destination_id: int | None = Field(gt=0, strict=True)
    amount_cents: Money
    on_date: date

    @model_validator(mode="after")
    def distinct_accounts(self):
        if self.source_id == self.destination_id:
            raise ValueError("Escolha contas diferentes")
        return self


def valid_date(value):
    if not date(2000, 1, 1) <= value <= today():
        raise HTTPException(422, "Data fora do período permitido.")


def label(account):
    return unseal(account.protected_label, account.user_id, "account", account.request_id)


def account_state(row):
    return {"label": label(row), "opening_cents": row.opening_cents,
            "opening_date": row.opening_date.isoformat(), "archived": row.archived,
            "version": row.version}


def account_revision(row):
    return unseal(row.protected_data, row.user_id, "account_revision", row.request_id)


def owned_account(db, uid, account_id, *, active=False):
    row = db.scalar(select(FinancialAccount).where(
        FinancialAccount.user_id == uid, FinancialAccount.id == account_id,
    ).with_for_update())
    if row is None:
        raise HTTPException(404, "Conta não encontrada.")
    if active and row.archived:
        raise HTTPException(409, "Reative a conta antes de registrar novas movimentações.")
    return row


@router.patch("/{account_id}")
def update_account(account_id: int, payload: AccountUpdate, user=Depends(current_user), db=Depends(get_db)):
    uid = user.id
    db.rollback()
    lock_wallet(db, uid)
    row = owned_account(db, uid, account_id)
    request_id = str(payload.request_id)
    data = payload.model_dump(mode="json", exclude={"request_id", "version"})
    prior = db.scalar(select(AccountRevision).where(
        AccountRevision.user_id == uid, AccountRevision.request_id == request_id,
    ).with_for_update())
    if prior:
        historical = account_revision(prior)["after"]
        if (prior.account_id != account_id or prior.version != payload.version + 1
                or any(historical[key] != value for key, value in data.items())):
            raise HTTPException(409, "Identificador já utilizado.")
        return {"id": account_id, **historical}
    if row.version != payload.version:
        raise HTTPException(409, "A conta foi alterada. Atualize antes de salvar.")
    valid_date(payload.opening_date)
    before = account_state(row)
    changes: dict[date, int] = defaultdict(int)
    changes[row.opening_date] -= row.opening_cents
    changes[payload.opening_date] += payload.opening_cents
    protect_funding_changes(db, uid, changes)
    row.protected_label = seal(payload.label, uid, "account", row.request_id)
    row.opening_date = payload.opening_date
    row.opening_cents = payload.opening_cents
    row.archived = payload.archived
    row.version += 1
    after = account_state(row)
    db.add(AccountRevision(user_id=uid, account_id=account_id, version=row.version, request_id=request_id,
                           changed_at=int(time.time()), protected_data=seal(
                               {"before": before, "after": after}, uid, "account_revision", request_id)))
    db.commit()
    return {"id": account_id, **after}


@router.get("/{account_id}/history")
def account_history(account_id: int, before: int | None = Query(default=None, ge=1),
                    user=Depends(current_user), db=Depends(get_db)):
    owned_account(db, user.id, account_id)
    query = select(AccountRevision).where(AccountRevision.user_id == user.id, AccountRevision.account_id == account_id)
    if before:
        query = query.where(AccountRevision.version < before)
    return [{"changed_at": revision.changed_at, **account_revision(revision)}
            for revision in db.scalars(query.order_by(AccountRevision.version.desc()).limit(50))]


@router.post("", status_code=201)
def create(payload: AccountInput, user=Depends(current_user), db=Depends(get_db)):
    valid_date(payload.opening_date)
    lock_wallet(db, user.id)
    key = str(payload.request_id)
    row = db.scalar(select(FinancialAccount).where(FinancialAccount.user_id == user.id,
                                                  FinancialAccount.request_id == key).with_for_update())
    if row:
        original = db.scalar(select(AccountRevision).where(
            AccountRevision.account_id == row.id, AccountRevision.user_id == user.id, AccountRevision.version == 1,
        ))
        state = account_revision(original)["before"] if original else account_state(row)
        if (state["opening_date"], state["opening_cents"], state["label"]) != (
            payload.opening_date.isoformat(), payload.opening_cents, payload.label,
        ):
            raise HTTPException(409, "Identificador já utilizado.")
    else:
        row = FinancialAccount(user_id=user.id, request_id=key, opening_date=payload.opening_date,
                               opening_cents=payload.opening_cents, protected_label=seal(payload.label, user.id, "account", key))
        db.add(row)
        db.commit()
    return {"id": row.id, "label": payload.label}


@router.post("/transfers", status_code=201)
def transfer(payload: TransferInput, user=Depends(current_user), db=Depends(get_db)):
    valid_date(payload.on_date)
    lock_wallet(db, user.id)
    data = payload.model_dump()
    data["request_id"] = str(payload.request_id)
    row = db.scalar(select(AccountTransfer).where(AccountTransfer.user_id == user.id,
                                                  AccountTransfer.request_id == data["request_id"]).with_for_update())
    if row:
        if any(getattr(row, k) != v for k, v in data.items()):
            raise HTTPException(409, "Identificador já utilizado.")
    else:
        for account_id in sorted(i for i in (payload.source_id, payload.destination_id) if i is not None):
            owned_account(db, user.id, account_id, active=True)
        row = AccountTransfer(user_id=user.id, **data)
        db.add(row)
        db.commit()
    return {"id": row.id, **data}


def transfer_candidates(uid, account_id, kind, amount, day):
    side = "source" if kind == "expense" else "destination"
    column = AccountTransfer.source_id if side == "source" else AccountTransfer.destination_id
    return select(AccountTransfer).where(
        AccountTransfer.user_id == uid, column == account_id, AccountTransfer.amount_cents == amount,
        AccountTransfer.on_date.between(day - timedelta(days=3), day + timedelta(days=3)),
    )


@router.get("/transfers/matches")
def matching_transfers(
    kind: Literal["income", "expense"], amount_cents: int = Query(gt=0, le=10_000_000_000),
    on_date: date = Query(), account_id: int | None = Query(default=None, gt=0),
    user=Depends(current_user), db=Depends(get_db),
):
    valid_date(on_date)
    if account_id is not None:
        owned_account(db, user.id, account_id)
    side = "source" if kind == "expense" else "destination"
    candidates = transfer_candidates(user.id, account_id, kind, amount_cents, on_date)
    rows = db.scalars(candidates.where(~select(TransferImportLink.id).where(
        TransferImportLink.transfer_id == AccountTransfer.id, TransferImportLink.side == side,
    ).exists()).order_by(AccountTransfer.on_date.desc(), AccountTransfer.id.desc()).limit(20))
    return [{"id": row.id, "on_date": row.on_date, "amount_cents": row.amount_cents,
             "source_id": row.source_id, "destination_id": row.destination_id} for row in rows]


@router.get("")
def accounts(as_of: date | None = None, include_archived: bool = False, user=Depends(current_user), db=Depends(get_db)):
    end = as_of or today()
    valid_date(end)
    balances: dict[int | None, int] = defaultdict(int)
    for account_id, delta in db.execute(select(Entry.account_id, func.sum(case(
        (Entry.kind == "income", Entry.amount_cents), else_=-Entry.amount_cents
    ))).where(Entry.user_id == user.id, Entry.on_date <= end).group_by(Entry.account_id)):
        balances[account_id] += int(delta)
    for column, sign in ((AccountTransfer.source_id, -1), (AccountTransfer.destination_id, 1)):
        for account_id, delta in db.execute(select(column, func.sum(AccountTransfer.amount_cents))
                .where(AccountTransfer.user_id == user.id, AccountTransfer.on_date <= end).group_by(column)):
            balances[account_id] += int(delta) * sign
    for account_id, amount in db.execute(select(Entry.account_id, func.sum(credits.amount_cents))
            .join(Entry, Entry.id == credits.entry_id).where(credits.user_id == user.id,
                credits.on_date <= end).group_by(Entry.account_id)):
        balances[account_id] += int(amount)
    for column, sign in ((AccountTransfer.source_id, 1), (AccountTransfer.destination_id, -1)):
        for account_id, amount in db.execute(select(column,func.sum(Reversal.amount_cents))
                .join(Reversal,Reversal.transfer_id==AccountTransfer.id)
                .where(Reversal.user_id==user.id,AccountTransfer.user_id==user.id,Reversal.on_date<=end).group_by(column)):
            balances[account_id]+=int(amount)*sign
    reserved: dict[int | None, int] = defaultdict(int)
    legacy = 0
    for model, sign in ((Contribution, 1), (GoalWithdrawal, -1)):
        for account_id, allocation, amount in db.execute(
            select(model.account_id, model.allocation, func.sum(model.amount_cents))
            .where(model.user_id == user.id, model.on_date <= end)
            .group_by(model.account_id, model.allocation)
        ):
            reserved[account_id] += sign * int(amount)
            if allocation is None:
                legacy += sign * int(amount)
    result = [{"id": None, "label": "Carteira padrão", "available_cents": balances[None] - reserved[None],
               "legacy_unallocated_cents": legacy, "reserved_cents": reserved[None]}]
    query = select(FinancialAccount).where(FinancialAccount.user_id == user.id).order_by(FinancialAccount.id)
    if not include_archived:
        query = query.where(FinancialAccount.archived.is_(False))
    for row in db.scalars(query):
        opening = row.opening_cents if row.opening_date <= end else 0
        result.append({"id": row.id, **account_state(row), "reserved_cents": reserved[row.id], "available_cents": opening + balances[row.id] - reserved[row.id]})
    return result
