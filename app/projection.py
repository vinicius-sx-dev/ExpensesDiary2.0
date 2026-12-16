"""Wallet prefix sums. Source events are authoritative. Always lock the owner first."""

from collections import defaultdict
from itertools import chain

from fastapi import HTTPException
from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    ForeignKey,
    Integer,
    Table,
    delete,
    event,
    insert,
    select,
)

from app.audit import remember
from app.db import Base, SessionLocal
from app.models import (
    Contribution,
    Entry,
    FinancialAccount,
    GoalWithdrawal,
    PurchaseRefund,
    Reversal,
    User,
)

days = Table(
    "wallet_days",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("on_date", Date, primary_key=True),
    *(
        Column(name, BigInteger, nullable=False)
        for name in ("cash_delta", "reserve_delta", "funds", "events", "available", "reserved")
    ),
)
state = Table(
    "wallet_state",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("version", Integer, nullable=False),
)
sources = (Entry, Contribution, GoalWithdrawal, FinancialAccount, Reversal, PurchaseRefund)


@event.listens_for(User, "after_insert")
def initialize(mapper, conn, user):
    conn.execute(insert(state).values(user_id=user.id, version=1))


def check(db, uid):
    if db.scalar(select(state.c.version).where(state.c.user_id == uid).with_for_update()) != 1:
        raise HTTPException(503, "Carteira aguardando reconciliação.")


def previous(db, uid, day):
    c = days.c
    return db.execute(
        select(c.available, c.reserved)
        .where(c.user_id == uid, c.on_date < day)
        .order_by(c.on_date.desc())
        .limit(1)
        .with_for_update()
    ).first() or (0, 0)


def accumulate(changes, model, row, sign):
    if model is Reversal and row.refund_id is None:
        return
    if model is FinancialAccount:
        day, cash = row.opening_date, row.opening_cents
    else:
        day, cash = row.on_date, row.amount_cents
    reserve = 0
    if model is Reversal or (model is Entry and row.kind != "income"):
        cash = -cash
    elif model in (Contribution, GoalWithdrawal):
        reserve = cash if model is Contribution else -cash
        cash = -reserve
    bucket = changes.setdefault(day, [0, 0, 0, 0])
    for i, value in enumerate((cash, reserve, int(model is Contribution), 1)):
        bucket[i] += sign * value


def materialize(uid, changes, initial):
    available, reserved = initial
    for day, (cash, reserve, funds, events) in sorted(changes.items()):
        if events == 0 and not any((cash, reserve, funds)):
            continue
        if events <= 0 or not 0 <= funds <= events:
            raise HTTPException(503, "Projeção inconsistente.")
        available += cash
        reserved += reserve
        yield dict(
            user_id=uid,
            on_date=day,
            cash_delta=cash,
            reserve_delta=reserve,
            funds=funds,
            events=events,
            available=available,
            reserved=reserved,
        )


def suffix(uid, first):
    return (days.c.user_id == uid) & (days.c.on_date >= first)


@event.listens_for(SessionLocal, "before_flush")
def project(db, context, instances):
    batches = defaultdict(dict)
    for row in chain(db.new, db.dirty, db.deleted):
        if not isinstance(row, sources):
            continue
        model = type(row)
        if row not in db.new:
            old = db.execute(
                select(model.__table__).where(model.id == row.id).with_for_update()
            ).one()
            if old.user_id != row.user_id:
                raise HTTPException(409, "Titular imutável.")
            if row in db.deleted or db.is_modified(row):
                fields = ("on_date","amount_cents","account_id","kind","category","goal_id","request_id","description","payment_method","essential")
                before = {field:getattr(old,field) for field in fields if hasattr(old,field)}
                if model is Entry and old.protected_context:
                    from app.crypto import unseal
                    before["context"] = unseal(old.protected_context,row.user_id,"entry",old.request_id)
                remember(db,row.user_id,model.__tablename__,row.id,
                         "delete" if row in db.deleted else "update",before)
            accumulate(batches[row.user_id], model, old, -1)
        if row not in db.deleted:
            accumulate(batches[row.user_id], model, row, 1)
    for uid, changes in sorted(batches.items()):
        changes = {k: v for k, v in changes.items() if any(v)}
        if not changes:
            continue
        db.scalar(select(User.id).where(User.id == uid).with_for_update())
        check(db, uid)
        first = min(changes)
        initial = previous(db, uid, first)
        affected = suffix(uid, first)
        for item in db.execute(select(days).where(affected).with_for_update()):
            delta = changes.setdefault(item.on_date, [0, 0, 0, 0])
            for i, value in enumerate(
                (item.cash_delta, item.reserve_delta, item.funds, item.events)
            ):
                delta[i] += value
        rows = list(materialize(uid, changes, initial))
        db.execute(delete(days).where(affected))
        if rows:
            db.execute(insert(days), rows)


def rebuild(db, uid, verify=False):
    if db.scalar(select(User.id).where(User.id == uid).with_for_update()) is None:
        raise ValueError("Unknown owner")
    changes = {}
    for model in sources:
        for row in db.execute(
            select(model.__table__).where(model.user_id == uid).with_for_update()
        ):
            accumulate(changes, model, row, 1)
    expected = list(materialize(uid, changes, (0, 0)))
    if not verify:
        db.execute(delete(days).where(days.c.user_id == uid))
        if expected:
            db.execute(insert(days), expected)
        db.execute(delete(state).where(state.c.user_id == uid))
        db.execute(insert(state).values(user_id=uid, version=1))
    actual = (
        db.execute(
            select(days).where(days.c.user_id == uid).order_by(days.c.on_date).with_for_update()
        )
        .mappings()
        .all()
    )
    if actual != expected:
        raise RuntimeError("Wallet reconciliation failed")
    check(db, uid)
