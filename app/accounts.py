"""Account balances derived from the ledger, openings and paired internal transfers."""
from collections import defaultdict
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import case, func, select

from app.balance import lock_wallet
from app.crypto import seal, unseal
from app.db import get_db
from app.models import AccountTransfer, Contribution, Entry, FinancialAccount, PurchaseRefund
from app.schemas import Money, Strict, today
from app.security import current_user

router = APIRouter(prefix="/accounts", tags=["Contas"])


class AccountInput(Strict):
    request_id: UUID
    label: str = Field(min_length=1, max_length=80)
    opening_date: date
    opening_cents: int = Field(strict=True, ge=-10_000_000_000, le=10_000_000_000)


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


@router.post("", status_code=201)
def create(payload: AccountInput, user=Depends(current_user), db=Depends(get_db)):
    valid_date(payload.opening_date)
    lock_wallet(db, user.id)
    key = str(payload.request_id)
    row = db.scalar(select(FinancialAccount).where(FinancialAccount.user_id == user.id,
                                                  FinancialAccount.request_id == key).with_for_update())
    if row:
        if (row.opening_date, row.opening_cents, label(row)) != (payload.opening_date, payload.opening_cents, payload.label):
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
    ids = {i for i in (payload.source_id, payload.destination_id) if i is not None}
    owned = set(db.scalars(select(FinancialAccount.id).where(FinancialAccount.user_id == user.id,
                                                             FinancialAccount.id.in_(ids))))
    if owned != ids:
        raise HTTPException(404, "Conta não encontrada.")
    data = payload.model_dump()
    data["request_id"] = str(payload.request_id)
    row = db.scalar(select(AccountTransfer).where(AccountTransfer.user_id == user.id,
                                                  AccountTransfer.request_id == data["request_id"]).with_for_update())
    if row:
        if any(getattr(row, k) != v for k, v in data.items()):
            raise HTTPException(409, "Identificador já utilizado.")
    else:
        row = AccountTransfer(user_id=user.id, **data)
        db.add(row)
        db.commit()
    return {"id": row.id, **data}


@router.get("")
def accounts(as_of: date | None = None, user=Depends(current_user), db=Depends(get_db)):
    end = as_of or today()
    valid_date(end)
    balances = defaultdict(int)
    for account_id, delta in db.execute(select(Entry.account_id, func.sum(case(
        (Entry.kind == "income", Entry.amount_cents), else_=-Entry.amount_cents
    ))).where(Entry.user_id == user.id, Entry.on_date <= end).group_by(Entry.account_id)):
        balances[account_id] += int(delta)
    for column, sign in ((AccountTransfer.source_id, -1), (AccountTransfer.destination_id, 1)):
        for account_id, delta in db.execute(select(column, func.sum(AccountTransfer.amount_cents))
                .where(AccountTransfer.user_id == user.id, AccountTransfer.on_date <= end).group_by(column)):
            balances[account_id] += int(delta) * sign
    for account_id, amount in db.execute(select(Entry.account_id, func.sum(PurchaseRefund.amount_cents))
            .join(Entry, Entry.id == PurchaseRefund.entry_id).where(PurchaseRefund.user_id == user.id,
                PurchaseRefund.on_date <= end).group_by(Entry.account_id)):
        balances[account_id] += int(amount)
    reserved = db.scalar(select(func.sum(Contribution.amount_cents)).where(
        Contribution.user_id == user.id, Contribution.on_date <= end))
    result = [{"id": None, "label": "Carteira padrão", "available_cents": balances[None] - int(reserved or 0)}]
    for row in db.scalars(select(FinancialAccount).where(FinancialAccount.user_id == user.id)
                          .order_by(FinancialAccount.id)):
        opening = row.opening_cents if row.opening_date <= end else 0
        result.append({"id": row.id, "label": label(row), "available_cents": opening + balances[row.id]})
    return result
