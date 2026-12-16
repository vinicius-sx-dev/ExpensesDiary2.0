import time
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select

from app.balance import lock_wallet, protect_funding_changes
from app.crypto import seal, unseal
from app.db import get_db
from app.models import AccountTransfer, PurchaseRefund, Reversal
from app.refunds import owned
from app.schemas import Strict, today
from app.security import current_user

router = APIRouter()


class Reverse(Strict):
    request_id: UUID
    on_date: date
    reason: str = Field(min_length=1, max_length=240, pattern=r"\S")


@router.post("/reversals/{kind}/{item_id}", status_code=201)
def reverse(
    kind: Literal["transfer", "refund"],
    item_id: int,
    payload: Reverse,
    user=Depends(current_user),
    db=Depends(get_db),
):
    uid = user.id
    lock_wallet(db, uid)
    refund = kind == "refund"
    original = owned(db, PurchaseRefund if refund else AccountTransfer, item_id, uid)
    if not original.on_date <= payload.on_date <= today():
        raise HTTPException(422, "Data incompatível com a operação.")
    key = str(payload.request_id)
    column = Reversal.refund_id if refund else Reversal.transfer_id
    prior = db.scalar(
        select(Reversal)
        .where(Reversal.user_id == uid, Reversal.request_id == key)
        .with_for_update()
    )
    if prior:
        if (
            getattr(prior, column.key) != item_id
            or prior.on_date != payload.on_date
            or unseal(prior.reason, uid, "reversal", key) != payload.reason
        ):
            raise HTTPException(409, "Identificador já utilizado.")
        return {"id": prior.id, "amount_cents": prior.amount_cents}
    if db.scalar(
        select(Reversal.id).where(column == item_id, Reversal.user_id == uid).with_for_update()
    ):
        raise HTTPException(409, "Operação já revertida.")
    if refund:
        protect_funding_changes(db, uid, {payload.on_date: -original.amount_cents})
    row = Reversal(
        user_id=uid,
        request_id=key,
        on_date=payload.on_date,
        amount_cents=original.amount_cents,
        created_at=int(time.time()),
        reason=seal(payload.reason, uid, "reversal", key),
        **{column.key: item_id},
    )
    db.add(row)
    db.commit()
    return {"id": row.id, "amount_cents": row.amount_cents}
