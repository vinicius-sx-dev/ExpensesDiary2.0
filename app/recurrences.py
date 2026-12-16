"""Conservative calendar recurrence detection over confirmed, net-positive days."""
from calendar import monthrange
from collections import defaultdict
from statistics import median_low


def detect_recurrences(rows):
    groups = defaultdict(lambda: defaultdict(int))
    labels = {}
    for row in rows:
        key = (row.merchant_evidence, row.account_id, row.kind, row.category)
        groups[key][row.on_date] += row.net_cents
        labels[key] = row.context["merchant"]

    result = []
    for key, daily in groups.items():
        days = sorted(daily)
        if len(days) < 3:
            continue
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        months = [day.year * 12 + day.month for day in days]
        consecutive_months = all(b == a + 1 for a, b in zip(months, months[1:]))
        calendar_day = any(all(abs(day.day - min(anchor, monthrange(day.year, day.month)[1])) <= 1
                               for day in days) for anchor in {day.day for day in days})
        if consecutive_months and calendar_day:
            cadence = "monthly"
        elif all(abs(gap - 14) <= 1 for gap in gaps):
            cadence = "fortnightly"
        elif all(abs(gap - 7) <= 1 for gap in gaps):
            cadence = "weekly"
        else:
            continue
        amount = median_low(daily.values())
        variation = median_low(abs(value - amount) for value in daily.values())
        result.append({
            "merchant": labels[key], "account_id": key[1], "kind": key[2], "category": key[3],
            "cadence": cadence, "occurrences": len(days), "first_date": days[0], "last_date": days[-1],
            "median_cents": amount, "min_cents": min(daily.values()), "max_cents": max(daily.values()),
            "median_deviation_cents": variation,
        })
    return sorted(result, key=lambda item: (item["last_date"], item["occurrences"]), reverse=True)
