"""Aportes são transferências internas: uma única fonte de débito do disponível."""
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import case, func, select

from app.models import Contribution, Entry, FinancialAccount, PurchaseRefund, GoalWithdrawal, User
from app.reserves import reserve_total


def lock_wallet(db, uid):
    # Todas as mutações do caixa usam a mesma ordem de locks, inclusive metas distintas.
    db.scalar(select(User).where(User.id == uid).with_for_update())


def balance_at(db, uid, end):
    net = int(db.scalar(select(func.coalesce(func.sum(
        case((Entry.kind == "income", Entry.amount_cents), else_=-Entry.amount_cents)
    ), 0)).where(Entry.user_id == uid, Entry.on_date <= end)))
    net += int(db.scalar(select(func.coalesce(func.sum(FinancialAccount.opening_cents), 0)).where(
        FinancialAccount.user_id == uid, FinancialAccount.opening_date <= end)))
    net += int(db.scalar(select(func.coalesce(func.sum(PurchaseRefund.amount_cents), 0)).where(
        PurchaseRefund.user_id == uid, PurchaseRefund.on_date <= end)))
    reserved = reserve_total(db, uid, end)
    return {"available_cents": net - reserved, "reserved_total_cents": reserved,
            "recorded_total_cents": net}


def ensure_funded(db, uid, on_date, amount):
    # Locking reads enxergam commits anteriores mesmo sob REPEATABLE READ do MySQL.
    flows = defaultdict(int)
    for day, kind, value in db.execute(select(Entry.on_date, Entry.kind, Entry.amount_cents)
            .where(Entry.user_id == uid).with_for_update()):
        flows[day] += value if kind == "income" else -value
    for day, value in db.execute(select(Contribution.on_date, Contribution.amount_cents)
            .where(Contribution.user_id == uid).with_for_update()):
        flows[day] -= value
    for day, value in db.execute(select(GoalWithdrawal.on_date, GoalWithdrawal.amount_cents)
            .where(GoalWithdrawal.user_id == uid).with_for_update()):
        flows[day] += value
    for day, value in db.execute(select(FinancialAccount.opening_date, FinancialAccount.opening_cents)
                                 .where(FinancialAccount.user_id == uid).with_for_update()):
        flows[day] += value
    for day, value in db.execute(select(PurchaseRefund.on_date, PurchaseRefund.amount_cents)
                                 .where(PurchaseRefund.user_id == uid).with_for_update()):
        flows[day] += value
    flows[on_date] -= amount
    running = 0
    for day in sorted(flows):
        running += flows[day]
        if day >= on_date and running < 0:
            raise HTTPException(409, "Saldo disponível insuficiente para o aporte. "
                "Registre a origem do dinheiro ou ajuste o valor/data. "
                "O aporte também precisa respeitar as movimentações posteriores.")


def protect_past_contributions(db, uid, entry, replacement=None):
    """Reject corrections only if they worsen a deficit on a recorded contribution day."""
    old = entry.amount_cents * (1 if entry.kind == "income" else -1)
    changes = {entry.on_date: -old}
    if replacement is not None:
        new = replacement.amount_cents * (1 if replacement.kind == "income" else -1)
        changes[replacement.on_date] = changes.get(replacement.on_date, 0) + new
    protect_funding_changes(db, uid, changes)


def protect_funding_changes(db, uid, changes):
    if all(delta >= 0 for delta in changes.values()):
        return
    first = min(changes)
    contribution_days = db.scalars(select(Contribution.on_date).where(
        Contribution.user_id == uid, Contribution.on_date >= first
    ).distinct().order_by(Contribution.on_date))
    for day in contribution_days:
        delta = sum(amount for when, amount in changes.items() if when <= day)
        if delta < 0 and balance_at(db, uid, day)["available_cents"] + delta < 0:
            raise HTTPException(409, "A alteração deixaria um aporte registrado sem saldo na data. Revise o aporte primeiro.")
