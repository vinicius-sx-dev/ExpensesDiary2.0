"""Run every 15 min: python -m app.advisor.notifications.

Regular notification messages work with the app closed. At-most-once dispatch:
ambiguous network outcomes are not retried, avoiding duplicate alerts. OS delivery
is not guaranteed. The owner chose to show amounts; "discreet_notifications" hides them.
Shop names never leave the server in a notification.
"""

import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from app.advisor.routes import preferences, suggestions_for
from app.advisor.suggestions import reais
from app.balance import lock_wallet
from app.config import settings
from app.crypto import unseal
from app.db import SessionLocal
from app.diagnosis import LABELS
from app.models import AdvisorSettings, Goal, LoginSession, Notification, PushDevice
from app.reserves import reserve_total
from app.security import digest

ZONE = ZoneInfo("America/Sao_Paulo")


DEFAULT_HOUR = 15


def alert_hour(pattern, pref):
    """Two hours before a known time; mid-afternoon when the bank only provides the date."""
    if pattern.get("hour") is None:
        return DEFAULT_HOUR
    return min(pattern["hour"] - 2, pref.quiet_start - 1)


def next_alert(pattern, now, pref):
    weekday, hour = pattern["weekday"], alert_hour(pattern, pref)
    if weekday is None:
        return None
    local = now.astimezone(ZONE)
    for days in range(8):
        day = local.date() + timedelta(days=days)
        if day.weekday() != weekday:
            continue
        if not pref.quiet_end <= hour < pref.quiet_start:
            continue
        due = datetime.combine(day, datetime.min.time(), tzinfo=ZONE).replace(hour=hour)
        if due > local:
            return due
    return None


def open_goal(db, uid, goal_id, day):
    goal = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.user_id == uid))
    if (goal and goal.target_cents and goal.deadline and goal.deadline >= day
            and reserve_total(db, uid, day, goal_id=goal_id) < goal.target_cents):
        return goal
    return None


def schedule_goal(db, uid, local, pref):
    if not pref.goal_reminders_enabled:
        return
    goal = open_goal(db, uid, pref.selected_goal_id, local.date())
    if not goal:
        return
    due = local.replace(day=goal.contribution_day, hour=pref.quiet_end, minute=0, second=0, microsecond=0)
    if due <= local:
        index = due.year * 12 + due.month
        year, month = divmod(index, 12)
        due = due.replace(year=year, month=month + 1)
    if due.date() > goal.deadline:
        return
    key = digest(f"goal-reminder:{uid}:{goal.id}:{due:%Y-%m}")
    if not db.get(Notification, key):
        row = Notification(id=key, user_id=uid, due_at=int(due.timestamp()), status="pending")
        row.data = {"kind": "goal_reminder", "goal_id": goal.id}
        db.add(row)


def push_ready():
    return bool(settings.advisor_push_enabled and settings.expo_access_token)


def budget_alerts(db, uid, day):
    """At most one alert per budget and level in the month."""
    from app.reporting import budget_usage

    for item in budget_usage(db, uid, day, day):
        if item["status"] != "within":
            yield digest(f"budget:{uid}:{item['id']}:{item['month']}:{item['status']}"), item


def add_pending(db, uid, key, due, data):
    if db.get(Notification, key) is None:
        row = Notification(id=key, user_id=uid, due_at=int(due.timestamp()), status="pending")
        row.data = data
        db.add(row)


def schedule(uid, now):
    local = now.astimezone(ZONE)
    with SessionLocal() as db:
        lock_wallet(db, uid)
        pref = preferences(db, uid)
        if not pref.notifications_enabled:
            return
        if pref.selected_goal_id:
            schedule_goal(db, uid, local, pref)
        if pref.bill_reminders_enabled:
            schedule_bills(db, uid, local, pref)
        if pref.budget_alerts_enabled:
            due = local if pref.quiet_end <= local.hour < pref.quiet_start else None
            for key, item in budget_alerts(db, uid, local.date()) if due else ():
                add_pending(db, uid, key, due, {"kind": "budget", "budget_id": item["id"], "level": item["status"]})
        try:
            found = suggestions_for(db, uid, pref)
        except HTTPException:
            found = []
        days = set()
        for item in found:  # Highest estimated saving first; one habit per day.
            due = next_alert(item, now, pref)
            if due and due.date() not in days:
                days.add(due.date())
                add_pending(db, uid, digest(f"advisor:{uid}:{due.date()}"), due, {"kind": "habit", "strategy": item["strategy"]})
        db.commit()


def open_bills(db, uid, due):
    from app.planning import LOOKBACK, load, occurrences

    start, end = due - timedelta(days=LOOKBACK + 4), due + timedelta(days=8)
    return [v for v in occurrences(*load(db, uid, start, end), start, end)
            if v["kind"] == "expense" and v["status"] == "open" and v["due_on"] == due]


def schedule_bills(db, uid, local, pref):
    """One notice per due date, in the first allowed hour of the chosen day."""
    when = local.replace(hour=pref.quiet_end, minute=0, second=0, microsecond=0)
    if when <= local:
        when += timedelta(days=1)
    due = when.date() + timedelta(days=pref.bill_days_before)
    if open_bills(db, uid, due):
        add_pending(db, uid, digest(f"bill:{uid}:{due}"), when, {"kind": "bill", "due_on": due.isoformat()})


def bill_message(bills, days, discreet):
    day = "hoje" if days == 0 else "amanhã" if days == 1 else f"em {days} dias"
    title = f"Uma conta vence {day}" if len(bills) == 1 else f"{len(bills)} contas vencem {day}"
    total = reais(sum(v["amount_cents"] for v in bills))
    return title, "Abra o app para ver." if discreet else f"Total de {total}. Abra o app para ver.", "plans"


def message_for(db, uid, data, pref, local):
    """Recompute from current data. None cancels an outdated alert."""
    kind = data.get("kind")
    if kind == "goal_reminder":
        goal = open_goal(db, uid, data["goal_id"], local.date())
        if (pref.goal_reminders_enabled and goal and goal.id == pref.selected_goal_id
                and goal.contribution_day == local.day):
            return "Um lembrete para sua meta", "Hoje é o dia que você escolheu para revisar seu aporte.", "plans"
    elif kind == "budget" and pref.budget_alerts_enabled:
        item = next((i for _, i in budget_alerts(db, uid, local.date())
                     if i["id"] == data["budget_id"] and i["status"] == data["level"]), None)
        if item:
            if pref.discreet_notifications:
                return "Um aviso do seu orçamento", "Abra o app para conferir seus limites.", "home"
            name = "geral" if item["category"] == "total" else LABELS.get(item["category"], item["category"])
            verb = "passou do limite" if item["status"] == "exceeded" else "está perto do limite"
            return (f"Seu orçamento {name} {verb}",
                    f"Você usou {reais(item['spent_cents'])} de {reais(item['limit_cents'])} neste mês.", "home")
    elif kind == "bill" and pref.bill_reminders_enabled:
        due = date.fromisoformat(data["due_on"])
        bills = open_bills(db, uid, due) if due >= local.date() else []
        if bills:
            return bill_message(bills, (due - local.date()).days, pref.discreet_notifications)
    elif kind == "habit":
        try:
            found = suggestions_for(db, uid, pref)
        except HTTPException:
            return None
        item = next((i for i in found if i["strategy"] == data["strategy"]), None)
        if item and item["weekday"] == local.weekday() and alert_hour(item, pref) == local.hour:
            if pref.discreet_notifications:
                return "Uma ideia para hoje", item["discreet_body"], "advisor"
            return item["title"], item["body"], "advisor"
    return None


def dispatch(key, now):
    with SessionLocal() as db:
        row = db.get(Notification, key)
        if row is None:
            return
        lock_wallet(db, row.user_id)
        db.refresh(row, with_for_update=True)
        if row.status != "pending" or row.due_at > now:
            return
        pref = preferences(db, row.user_id)
        local = datetime.fromtimestamp(now, ZONE)
        kind = row.data.get("kind")
        # Bills have a date: they never wait for the tips, nor use their weekly quota.
        recent = [] if kind == "bill" else [
            sent.sent_at
            for sent in db.scalars(
                select(Notification).where(
                    Notification.user_id == row.user_id, Notification.sent_at >= now - 7 * 86400
                )
            )
            if sent.data.get("kind") != "bill"
        ]
        daily = any(at >= now - 86400 for at in recent)
        if (
            not pref.notifications_enabled
            or row.due_at < now - 3600
            or local.hour < pref.quiet_end
            or local.hour >= pref.quiet_start
            or len(recent) >= pref.max_per_week
            or daily
        ):
            row.status = "cancelled"
            db.commit()
            return
        message = message_for(db, row.user_id, row.data, pref, local)
        if message is None:
            row.status = "cancelled"
            db.commit()
            return
        title, body, screen = message
        devices = list(
            db.scalars(
                select(PushDevice)
                .join(LoginSession, PushDevice.session_id == LoginSession.id)
                .where(
                    PushDevice.user_id == row.user_id,
                    LoginSession.user_id == row.user_id,
                    LoginSession.revoked.is_(False),
                    LoginSession.expires_at > now,
                )
                .limit(5)
            )
        )
        if not devices:
            row.status = "cancelled"
            db.commit()
            return
        # One device per user avoids duplicate alerts across devices.
        device = devices[0]
        token = unseal(device.protected_token, row.user_id, "push", device.token_hash)
        row.status, row.sent_at = "dispatching", now
        row.data = {"kind": kind, "token_hash": device.token_hash}
        db.commit()  # Claim before network. Never automatically resend a claimed message.
        try:
            with httpx.Client(timeout=10, follow_redirects=False) as client:
                response = client.post(
                    "https://exp.host/--/api/v2/push/send",
                    headers={"Authorization": "Bearer " + settings.expo_access_token},
                    json={
                        "to": token,
                        "title": title,
                        "body": body,
                        "data": {"screen": screen},
                        "sound": "default",
                        "channelId": "advisor",
                        "ttl": 3600,
                    },
                )
                response.raise_for_status()
                ticket = response.json()["data"]
                if ticket.get("status") == "ok" and isinstance(ticket.get("id"), str):
                    row.status = "receipt_pending"
                    row.data = {"kind": kind, "ticket": ticket["id"], "token_hash": device.token_hash}
                else:
                    row.status = "rejected"
                    if ticket.get("details", {}).get("error") == "DeviceNotRegistered":
                        db.delete(device)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            row.status = "unknown"
        db.commit()


def receipts(now):
    with SessionLocal() as db:
        rows = list(
            db.scalars(
                select(Notification)
                .where(Notification.status == "receipt_pending", Notification.sent_at < now - 900)
                .limit(100)
            )
        )
        if not rows:
            return
        tickets = {r.data["ticket"]: r for r in rows}
        try:
            with httpx.Client(timeout=10, follow_redirects=False) as client:
                response = client.post(
                    "https://exp.host/--/api/v2/push/getReceipts",
                    headers={"Authorization": "Bearer " + settings.expo_access_token},
                    json={"ids": list(tickets)},
                )
                response.raise_for_status()
                results = response.json()["data"]
            for ticket, row in tickets.items():
                receipt = results.get(ticket)
                if receipt:
                    row.status = (
                        "provider_accepted" if receipt.get("status") == "ok" else "rejected"
                    )
                    if receipt.get("details", {}).get("error") == "DeviceNotRegistered":
                        device = db.get(PushDevice, row.data["token_hash"])
                        if device and device.user_id == row.user_id:
                            db.delete(device)
                elif row.sent_at < now - 86400:
                    row.status = "unknown"
            db.commit()
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            return


def run():
    if not push_ready():
        return
    now = int(time.time())
    receipts(now)
    # Process due work first so a new schedule cannot suppress yesterday's due job.
    with SessionLocal() as db:
        keys = list(
            db.scalars(
                select(Notification.id)
                .where(Notification.status == "pending", Notification.due_at <= now)
                .order_by(Notification.due_at)
                .limit(100)
            )
        )
    for key in keys:
        dispatch(key, now)
    cursor = 0
    while True:
        with SessionLocal() as db:
            ids = list(
                db.scalars(
                    select(AdvisorSettings.user_id)
                    .where(AdvisorSettings.user_id > cursor)
                    .order_by(AdvisorSettings.user_id)
                    .limit(100)
                )
            )
        if not ids:
            break
        for uid in ids:
            schedule(uid, datetime.fromtimestamp(now, ZONE))
        cursor = ids[-1]


if __name__ == "__main__":
    run()
