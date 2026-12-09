"""Calendar-based, interest-free scenarios for money still to be reserved."""
from datetime import date


def project_goal(target_cents, saved_cents, deadline, planned_cents, contribution_day, as_of):
    remaining = max(0, target_cents - saved_cents)
    month = as_of.year * 12 + as_of.month - 1
    first = month + (as_of.day >= contribution_day)
    last = deadline.year * 12 + deadline.month - 1 - (deadline.day < contribution_day)
    periods = max(0, last - first + 1)
    required = (remaining + periods - 1) // periods if periods else None

    def schedule_date(index):
        year, month_index = divmod(index, 12)
        return date(year, month_index + 1, contribution_day).isoformat() if 1 <= year <= 9999 else None

    estimated = None
    if remaining and planned_cents:
        payments = (remaining + planned_cents - 1) // planned_cents
        estimated = schedule_date(first + payments - 1)
    return {
        "remaining_cents": remaining,
        "periods_until_deadline": periods,
        "monthly_required_cents": required if remaining else 0,
        "monthly_planned_cents": planned_cents,
        "next_planned_date": schedule_date(first) if remaining and planned_cents else None,
        "estimated_completion_date": estimated,
        "shortfall_at_deadline_cents": max(0, remaining - periods * planned_cents),
    }
