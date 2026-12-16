"""Signed reserve movements. Amounts stored on each side remain positive."""
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import func, select, union_all

from app.models import Contribution, GoalWithdrawal

reserve_flows = union_all(
    select(Contribution.user_id, Contribution.goal_id, Contribution.on_date, Contribution.amount_cents),
    select(GoalWithdrawal.user_id, GoalWithdrawal.goal_id, GoalWithdrawal.on_date, -GoalWithdrawal.amount_cents),
).subquery().c


def reserve_total(db, uid, end, *, start=None, goal_id=None):
    query = select(func.coalesce(func.sum(reserve_flows.amount_cents), 0)).where(
        reserve_flows.user_id == uid, reserve_flows.on_date <= end,
    )
    if start is not None:
        query = query.where(reserve_flows.on_date >= start)
    if goal_id is not None:
        query = query.where(reserve_flows.goal_id == goal_id)
    return int(db.scalar(query))


def protect_reserve(db, uid, goal_id, on_date, amount, account_id=None):
    """Call under the user lock. Check every affected day, including later withdrawals."""
    flows = defaultdict(int)
    flows[on_date] -= amount
    for model, sign in ((Contribution, 1), (GoalWithdrawal, -1)):
        rows = select(model.on_date, model.amount_cents).where(
            model.user_id == uid, model.goal_id == goal_id, model.account_id == account_id,
        ).with_for_update()
        for day, cents in db.execute(rows):
            flows[day] += sign * cents
    running = 0
    for day in sorted(flows):
        running += flows[day]
        if day >= on_date and running < 0:
            raise HTTPException(409, "Reserva insuficiente nesta data ou em uma data posterior.")
