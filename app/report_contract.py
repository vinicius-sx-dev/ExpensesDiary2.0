"""Weekly API amounts in integer BRL cents."""

from typing import Literal

from pydantic import Field

from app.schemas import Insight, Strict


class PeriodAmount(Strict):
    category: str
    amount_cents: int


class ExpenseAmount(PeriodAmount):
    essential_cents: int
    unknown_cents: int
    nonessential_cents: int


class DailyAmount(Strict):
    date: str
    income_cents: int
    expense_cents: int


class BudgetStatus(Strict):
    id: int
    month: str
    category: str
    limit_cents: int
    spent_cents: int
    remaining_cents: int
    status: Literal["exceeded", "attention", "within"]


class Projection(Strict):
    remaining_cents: int
    periods_until_deadline: int
    monthly_required_cents: int | None
    monthly_planned_cents: int
    next_planned_date: str | None
    estimated_completion_date: str | None
    shortfall_at_deadline_cents: int


class GoalStatus(Strict):
    id: int
    title: str
    deadline: str
    target_cents: int
    saved_cents: int
    remaining_cents: int
    required_weekly_cents: int
    projection: Projection
    status: Literal["completed", "overdue", "in_progress"]


class WeeklyData(Strict):
    week_start: str
    week_end: str
    partial: bool
    currency: Literal["BRL"]
    income_cents: int
    expense_cents: int
    net_cents: int
    reserved_cents: int = Field(description="Alias V3 de contributed_week_cents.")
    withdrawn_cents: int = Field(description="Alias V3 de withdrawn_week_cents.")
    contributed_week_cents: int = Field(description="Aportes brutos da semana.")
    withdrawn_week_cents: int = Field(description="Resgates da semana.")
    net_reserved_week_cents: int = Field(description="Aportes menos resgates da semana.")
    reserved_total_cents: int = Field(description="Reserva acumulada até o fim do período.")
    recorded_total_cents: int
    available_cents: int
    unreserved_flow_cents: int
    required_weekly_cents: int
    goal_gap_cents: int
    categories: list[ExpenseAmount]
    income_categories: list[PeriodAmount]
    daily: list[DailyAmount]
    budgets: list[BudgetStatus]
    goals: list[GoalStatus]
    note: str
    insight: Insight | None = None
    insight_revision: str | None = None
    insight_generated_at: str | None = None
