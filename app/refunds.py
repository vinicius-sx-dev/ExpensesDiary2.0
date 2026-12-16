"""Net credits by effective date. All callers hold the wallet lock for writes."""

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select, union_all

from app.models import Entry, PurchaseRefund, Reversal

credits = (
    union_all(
        select(
            PurchaseRefund.user_id,
            PurchaseRefund.entry_id,
            PurchaseRefund.on_date,
            PurchaseRefund.amount_cents,
        ),
        select(Reversal.user_id, PurchaseRefund.entry_id, Reversal.on_date, -Reversal.amount_cents)
        .join(PurchaseRefund, PurchaseRefund.id == Reversal.refund_id)
        .where(PurchaseRefund.user_id == Reversal.user_id),
    )
    .subquery()
    .c
)


def owned(db, model, item_id, user_id):
    item = db.scalar(
        select(model).where(model.id == item_id, model.user_id == user_id).with_for_update()
    )
    if item is None:
        raise HTTPException(404, "Registro não encontrado")
    return item


def peak_credit(db, purchase, proposed=None):
    flows = defaultdict(int)
    for day, value in db.execute(
        select(credits.on_date, credits.amount_cents).where(
            credits.user_id == purchase.user_id, credits.entry_id == purchase.id
        )
    ):
        flows[day] += int(value)
    if proposed:
        flows[proposed.on_date] += proposed.amount_cents
    peak = running = 0
    for day in sorted(flows):
        running += flows[day]
        peak = max(peak, running)
    return peak, min(flows, default=None)


def record_refund(db, uid, item_id, payload):
    purchase = owned(db, Entry, item_id, uid)
    data = payload.model_dump()
    data["request_id"] = str(payload.request_id)
    existing = db.scalar(
        select(PurchaseRefund)
        .where(PurchaseRefund.user_id == uid, PurchaseRefund.request_id == data["request_id"])
        .with_for_update()
    )
    if existing:
        if existing.entry_id != item_id or any(getattr(existing, k) != v for k, v in data.items()):
            raise HTTPException(409, "Identificador já utilizado.")
        return existing
    if purchase.kind != "expense" or payload.on_date < purchase.on_date:
        raise HTTPException(422, "Estorno incompatível com a compra ou data.")
    if peak_credit(db, purchase, payload)[0] > purchase.amount_cents:
        raise HTTPException(409, "O valor supera o saldo estornável desta compra.")
    row = PurchaseRefund(user_id=uid, entry_id=item_id, **data)
    db.add(row)
    db.flush()
    return row
