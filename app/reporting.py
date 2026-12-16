"""Read model shared by API, analyst and weekly scheduler."""

import calendar
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import case, func, literal, select, union_all

from app.balance import balance_at
from app.goal_projection import project_goal
from app.models import Budget, Contribution, Entry, Goal
from app.refunds import credits
from app.reserves import reserve_flows, reserve_total
from app.schemas import today

# Economic flows differ from cash direction for a linked reimbursement.
income_and_consumption = (
    union_all(
        select(
            Entry.user_id,
            Entry.on_date,
            Entry.kind,
            Entry.category,
            Entry.amount_cents,
            Entry.essential,
            Entry.essential_reviewed,
        ),
        select(
            credits.user_id,
            credits.on_date,
            literal("expense"),
            Entry.category,
            -credits.amount_cents,
            Entry.essential,
            Entry.essential_reviewed,
        ).join(Entry, Entry.id == credits.entry_id),
    )
    .subquery()
    .c
)


def summarize_period(db, uid, start, end, *, category=None):
    ledger = income_and_consumption
    filters = [ledger.user_id == uid, ledger.on_date.between(start, end)]
    if category is not None:
        filters.append(ledger.category == category)
    sums = db.execute(
        select(
            ledger.kind,
            ledger.category,
            func.sum(ledger.amount_cents),
            func.sum(case((ledger.essential_reviewed.is_(False), ledger.amount_cents), else_=0)),
            func.sum(case((ledger.essential.is_(True), ledger.amount_cents), else_=0)),
        )
        .where(*filters)
        .group_by(ledger.kind, ledger.category)
        .order_by(ledger.kind, ledger.category)
    )
    groups = []
    totals = {"income": 0, "expense": 0}
    for kind, slug, amount, unknown, essential in sums:
        totals[kind] += int(amount)
        groups.append(
            {
                "kind": kind,
                "category": slug,
                "amount_cents": int(amount),
                "essential_cents": int(essential),
                "unknown_cents": int(unknown),
                "nonessential_cents": int(amount - essential - unknown),
            }
        )
    return {
        "start": start,
        "end": end,
        "income_cents": totals["income"],
        "expense_cents": totals["expense"],
        "net_cents": totals["income"] - totals["expense"],
        "categories": groups,
    }


def sum_entries(db, uid, start, end, kind):
    return int(
        db.scalar(
            select(func.coalesce(func.sum(income_and_consumption.amount_cents), 0)).where(
                income_and_consumption.user_id == uid,
                income_and_consumption.on_date >= start,
                income_and_consumption.on_date <= end,
                income_and_consumption.kind == kind,
            )
        )
    )


def build_report(db, uid, start):
    end = min(start + timedelta(days=6), today())
    income = sum_entries(db, uid, start, end, "income")
    spent = sum_entries(db, uid, start, end, "expense")
    breakdown = [
        {
            "category": c,
            "amount_cents": int(a),
            "essential_cents": int(e),
            "unknown_cents": int(u),
            "nonessential_cents": int(a - e - u),
        }
        for c, a, e, u in db.execute(
            select(
                income_and_consumption.category,
                func.sum(income_and_consumption.amount_cents),
                func.sum(
                    case(
                        (
                            income_and_consumption.essential.is_(True),
                            income_and_consumption.amount_cents,
                        ),
                        else_=0,
                    )
                ),
                func.sum(
                    case(
                        (
                            income_and_consumption.essential_reviewed.is_(False),
                            income_and_consumption.amount_cents,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(
                income_and_consumption.user_id == uid,
                income_and_consumption.kind == "expense",
                income_and_consumption.on_date.between(start, end),
            )
            .group_by(income_and_consumption.category)
        )
    ]
    income_breakdown = [
        {"category": category, "amount_cents": int(amount)}
        for category, amount in db.execute(
            select(income_and_consumption.category, func.sum(income_and_consumption.amount_cents))
            .where(
                income_and_consumption.user_id == uid,
                income_and_consumption.kind == "income",
                income_and_consumption.on_date.between(start, end),
            )
            .group_by(income_and_consumption.category)
        )
    ]
    daily_values = {
        (day, kind): int(amount)
        for day, kind, amount in db.execute(
            select(
                income_and_consumption.on_date,
                income_and_consumption.kind,
                func.sum(income_and_consumption.amount_cents),
            )
            .where(
                income_and_consumption.user_id == uid,
                income_and_consumption.on_date.between(start, end),
            )
            .group_by(income_and_consumption.on_date, income_and_consumption.kind)
        )
    }
    daily = [
        {
            "date": str(start + timedelta(days=i)),
            "income_cents": daily_values.get((start + timedelta(days=i), "income"), 0),
            "expense_cents": daily_values.get((start + timedelta(days=i), "expense"), 0),
        }
        for i in range((end - start).days + 1)
    ]
    budget_rows = budget_usage(db,uid,start,end)
    goals = []
    saved_by_goal = dict(
        db.execute(
            select(reserve_flows.goal_id, func.sum(reserve_flows.amount_cents))
            .where(reserve_flows.user_id == uid, reserve_flows.on_date <= end)
            .group_by(reserve_flows.goal_id)
        ).all()
    )
    for g in db.scalars(select(Goal).where(Goal.user_id == uid).order_by(Goal.id)):
        if not g.target_cents or g.deadline is None:
            continue
        saved = int(saved_by_goal.get(g.id, 0))
        remaining = max(0, g.target_cents - saved)
        weeks = max(1, ((g.deadline - end).days + 6) // 7)
        goals.append(
            {
                "id": g.id,
                "title": g.title,
                "deadline": str(g.deadline),
                "target_cents": g.target_cents,
                "saved_cents": saved,
                "remaining_cents": remaining,
                "required_weekly_cents": (remaining + weeks - 1) // weeks,
                "projection": project_goal(
                    g.target_cents,
                    saved,
                    g.deadline,
                    g.planned_monthly_cents,
                    g.contribution_day,
                    end,
                ),
                "status": "completed"
                if remaining == 0
                else "overdue"
                if g.deadline < end
                else "in_progress",
            }
        )
    reserve_delta = reserve_total(db, uid, end, start=start)
    reserved = int(
        db.scalar(
            select(func.coalesce(func.sum(Contribution.amount_cents), 0)).where(
                Contribution.user_id == uid,
                Contribution.on_date.between(start, end),
            )
        )
    )
    planned = sum(g["required_weekly_cents"] for g in goals if g["status"] != "completed")
    return {
        "week_start": str(start),
        "week_end": str(end),
        "partial": end < start + timedelta(days=6),
        "currency": "BRL",
        **balance_at(db, uid, end),
        "income_cents": income,
        "expense_cents": spent,
        "net_cents": income - spent,
        "reserved_cents": reserved,
        "contributed_week_cents": reserved,
        "withdrawn_week_cents": reserved - reserve_delta,
        "net_reserved_week_cents": reserve_delta,
        "withdrawn_cents": reserved - reserve_delta,
        "unreserved_flow_cents": income - spent - reserve_delta,
        "required_weekly_cents": planned,
        "goal_gap_cents": max(0, planned - max(0, income - spent - reserve_delta)),
        "categories": breakdown,
        "income_categories": income_breakdown,
        "daily": daily,
        "budgets": budget_rows,
        "goals": goals,
        "note": "Fluxo apenas dos lançamentos informados. Ausência de receita não significa renda zero. Aportes reduzem o saldo disponível e aumentam a reserva dos objetivos, sem duplicar despesas de consumo. O saldo considera todo o histórico informado até o fim do período, não confirma saldo bancário. Necessidade semanal é uma estimativa; receita mensal pode cair em outra semana.",
    }


def week(value):
    start = value or today() - timedelta(days=today().weekday())
    if start.weekday() != 0 or start > today() or start < date(2000, 1, 1):
        raise HTTPException(422, "Informe uma segunda-feira passada ou atual")
    return start


def budget_usage(db,uid,start,end):
    # A week may cross months: compare each month's cumulative spending with its own full budget.
    months = sorted({start.replace(day=1), end.replace(day=1)})
    budget_rows = []
    planned = db.scalars(
        select(Budget).where(Budget.user_id == uid, Budget.month.in_(months))
        .order_by(Budget.month,Budget.id)
    ).all()
    for month in months:
        budgets = [row for row in planned if row.month == month]
        if not budgets:
            continue
        cutoff = min(
            end, date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])
        )
        ledger = income_and_consumption
        totals = dict(
            db.execute(
                select(ledger.category, func.sum(ledger.amount_cents))
                .where(
                    ledger.user_id == uid,
                    ledger.kind == "expense",
                    ledger.on_date.between(month, cutoff),
                )
                .group_by(ledger.category)
            ).all()
        )
        total = sum(totals.values())
        for b in budgets:
            used = int(total if b.category == "total" else totals.get(b.category, 0))
            budget_rows.append(
                {
                    "id": b.id,
                    "month": str(month),
                    "category": b.category,
                    "limit_cents": b.limit_cents,
                    "spent_cents": used,
                    "remaining_cents": b.limit_cents - used,
                    "status": "exceeded"
                    if used > b.limit_cents
                    else "attention"
                    if used * 100 >= b.limit_cents * 80
                    else "within",
                }
            )
    return budget_rows
