"""Aportes são transferências internas: uma única fonte de débito do disponível."""

from fastapi import HTTPException
from sqlalchemy import case, func, select

from app.models import Entry, FinancialAccount, User
from app.projection import check, days, previous
from app.refunds import credits
from app.reserves import reserve_total


def lock_wallet(db, uid):
    # Todas as mutações do caixa usam a mesma ordem de locks, inclusive metas distintas.
    db.scalar(select(User).where(User.id == uid).with_for_update())


def balance_at(db, uid, end):
    net = int(
        db.scalar(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (Entry.kind == "income", Entry.amount_cents), else_=-Entry.amount_cents
                        )
                    ),
                    0,
                )
            ).where(Entry.user_id == uid, Entry.on_date <= end)
        )
    )
    net += int(
        db.scalar(
            select(func.coalesce(func.sum(FinancialAccount.opening_cents), 0)).where(
                FinancialAccount.user_id == uid, FinancialAccount.opening_date <= end
            )
        )
    )
    net += int(
        db.scalar(
            select(func.coalesce(func.sum(credits.amount_cents), 0)).where(
                credits.user_id == uid, credits.on_date <= end
            )
        )
    )
    reserved = reserve_total(db, uid, end)
    return {
        "available_cents": net - reserved,
        "reserved_total_cents": reserved,
        "recorded_total_cents": net,
    }


def ensure_funded(db, uid, on_date, amount):
    check(db, uid)
    c = days.c
    # Include the preceding checkpoint only when the proposed day is absent.
    later = db.execute(
        select(c.on_date, c.available)
        .where(c.user_id == uid, c.on_date >= on_date)
        .order_by(c.on_date)
        .with_for_update()
    ).all()
    if any(value < amount for _, value in later) or (
        (not later or later[0].on_date != on_date) and previous(db, uid, on_date)[0] < amount
    ):
        raise HTTPException(
            409,
            "Saldo disponível insuficiente para o aporte. "
            "Registre a origem do dinheiro ou ajuste o valor/data. "
            "O aporte também precisa respeitar as movimentações posteriores.",
        )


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
    check(db, uid)
    c = days.c
    points = iter(sorted(changes.items()))
    point = next(points, None)
    delta = 0
    rows = db.execute(
        select(c.on_date, c.available)
        .where(c.user_id == uid, c.on_date >= min(changes), c.funds > 0)
        .order_by(c.on_date)
        .with_for_update()
    )
    for day, available in rows:
        while point and point[0] <= day:
            delta += point[1]
            point = next(points, None)
        if delta < 0 and available + delta < 0:
            raise HTTPException(
                409,
                "A alteração deixaria um aporte registrado sem saldo na data. Revise o aporte primeiro.",
            )
