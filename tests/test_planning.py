from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from hypothesis import given, settings as fuzz, strategies as st
from sqlalchemy import select
from test_security_finance import login

from app import client_errors, planning
from app.advisor import notifications as n
from app.db import SessionLocal
from app.models import AdvisorSettings, ClientError, Notification, PlannedItem, User
from app.monitoring import SCHEMA

DAY = date(2026, 12, 25)


def plan(**extra):
    return {"kind": "expense", "title": "Aluguel", "category": "aluguel", "amount_cents": 120000, "cadence": "monthly",
            "first_due": "2026-12-28", "installments": None, "installment_from": 1, **extra}


SALARY = plan(kind="income", title="Salário", category="salario", amount_cents=420000, first_due="2026-12-05")


def movement(id, kind="expense", category="mercado", cents=5000, day=DAY, merchant="", description=""):
    return SimpleNamespace(id=id, kind=kind, category=category, amount_cents=cents, on_date=day,
                           description=description, context={"merchant": merchant})


def compute(items, entries=(), available=100000, goals=0, settlements=(), first_day=None, as_of=DAY):
    items = list(enumerate(items, 1))
    start, end = as_of - timedelta(days=35), as_of + timedelta(days=100)
    found = planning.occurrences(items, list(settlements), list(entries), start, end)
    return planning.calculate(as_of, available, found, lambda a, b: goals if a == as_of else 0, items, list(entries), first_day)


def test_ready_check_follows_the_last_migration():
    head = ScriptDirectory.from_config(Config(str(Path(__file__).parents[1] / "alembic.ini"))).get_current_head()
    assert SCHEMA == head


@pytest.mark.parametrize("extra,expected", [
    ({"first_due": "2026-01-31"}, ["2026-02-28", "2026-03-31", "2026-04-30"]),
    ({"first_due": "2026-04-30", "cadence": "once"}, ["2026-04-30"]),
    ({"first_due": "2026-01-05", "cadence": "fortnightly", "installments": 5, "installment_from": 2}, ["2026-02-02", "2026-02-16"]),
    ({"first_due": "2024-02-29", "cadence": "yearly"}, ["2026-02-28"]),
    ({"first_due": "2026-05-01"}, []),
])
def test_due_dates(extra, expected):
    found = [str(d) for d, _ in planning.due_dates(plan(**extra), date(2026, 2, 1), date(2026, 4, 30))]
    assert found == expected


def test_installments_are_numbered_and_end():
    item = plan(first_due="2026-12-10", installments=10, installment_from=9)
    assert list(planning.due_dates(item, date(2026, 1, 1), date(2028, 1, 1))) == [
        (date(2026, 12, 10), 9), (date(2027, 1, 10), 10)]


def test_daily_amount_until_the_next_salary():
    paid = movement(1, "income", "salario", 420000, date(2026, 12, 5))
    # R$ 1.000 - R$ 120 of internet - R$ 100 promised to a goal, over 11 days (25/12 to 04/01).
    value = compute([SALARY, plan(title="Internet", category="internet", amount_cents=12000)], [paid], goals=10000)
    assert (value["until"], value["days"], value["basis"]) == (date(2027, 1, 4), 11, "income")
    assert value["bills_cents"] == 12000 and value["daily_cents"] == 78000 // 11
    assert value["income"] == {"item_id": 1, "title": "Salário", "due_on": date(2027, 1, 5), "amount_cents": 420000, "late": False}
    # Expected money never enters the main number.
    assert value["after_income"] == {"from": date(2027, 1, 5), "until": date(2027, 2, 4), "amount_cents": 420000,
                                     "daily_cents": (420000 - 12000) // 31}


def test_spending_today_reduces_today_and_not_the_other_days():
    before = compute([], available=70000)
    after = compute([], [movement(1, cents=4000)], available=66000)
    assert before["days"] == 7 and before["daily_cents"] == after["daily_cents"] == 10000
    assert after["today_left_cents"] == 6000 and after["tomorrow_cents"] == 66000 // 6
    over = compute([], [movement(1, cents=22000)], available=48000)
    assert over["today_left_cents"] == -12000 and over["tomorrow_cents"] == 8000


def test_late_salary_is_shown_apart():
    value = compute([{**SALARY, "first_due": "2026-12-23"}], available=30000)
    assert value["income"]["late"] and value["until"] == date(2027, 1, 22)
    assert value["daily_cents"] == 30000 // 29 and value["after_income"]["daily_cents"] == 450000 // 29


def test_missing_money_is_said_and_never_negative():
    value = compute([plan()], available=50000)
    assert value["short_cents"] == 70000 and value["daily_cents"] == 0 == value["tomorrow_cents"]


def test_smaller_income_does_not_end_the_period():
    extra = plan(kind="income", title="Aula", category="freelance", amount_cents=10000, cadence="weekly", first_due="2026-12-28")
    value = compute([SALARY, extra], [movement(1, "income", "salario", 420000, date(2026, 12, 5))])
    assert value["until"] == date(2027, 1, 4) and value["expected_cents"] == 20000
    assert value["expected_daily_cents"] == 120000 // 11 > value["daily_cents"]


@pytest.mark.parametrize("entry,paid", [
    (movement(1, category="aluguel", cents=120000, day=date(2026, 12, 26)), True),
    (movement(1, category="aluguel", cents=128000, day=date(2026, 12, 22)), True),
    (movement(1, category="outros", cents=121000, day=date(2026, 12, 27), merchant="Imobiliária Aluguel Certo"), True),
    (movement(1, category="outros", cents=120000, day=date(2026, 12, 27), merchant="Loja"), False),
    (movement(1, category="aluguel", cents=30000, day=date(2026, 12, 26)), False),
    (movement(1, category="aluguel", cents=120000, day=date(2026, 12, 12)), False),
])
def test_a_recorded_payment_is_not_counted_twice(entry, paid):
    items = [(1, plan())]
    found = planning.occurrences(items, [], [entry], date(2026, 12, 20), date(2027, 1, 10))
    assert [(v["status"], v["automatic"]) for v in found] == [("paid", True) if paid else ("open", False)]


def test_one_payment_settles_one_bill_and_the_owner_has_the_last_word():
    items = [(1, plan(title="Netflix", category="streaming", amount_cents=5590)),
             (2, plan(title="Spotify", category="streaming", amount_cents=5190))]
    entry = movement(9, category="streaming", cents=5590, day=date(2026, 12, 28), merchant="NETFLIX.COM")
    window = date(2026, 12, 20), date(2027, 1, 10)
    assert [(v["title"], v["status"]) for v in planning.occurrences(items, [], [entry], *window)] == [
        ("Netflix", "paid"), ("Spotify", "open")]
    said = SimpleNamespace(item_id=1, due_on=date(2026, 12, 28), status="open", entry_id=None)
    found = planning.occurrences(items[:1], [said], [entry], *window)
    assert found[0]["status"] == "open"


def test_rhythm_ignores_fixed_costs_and_tells_when_the_money_ends():
    entries = [movement(i, cents=8000, day=DAY - timedelta(days=i)) for i in range(1, 29)]
    entries.append(movement(99, category="aluguel", cents=150000, day=date(2026, 12, 3)))
    value = compute([], entries, available=20000, first_day=DAY - timedelta(days=28))
    assert value["pace"] == {"daily_cents": 8000, "ends_cents": 20000 - 8000 * 7, "window_days": 28,
                             "runs_out_on": date(2026, 12, 27)}
    assert compute([], entries[:5], first_day=DAY - timedelta(days=5))["pace"] is None


def test_goal_promise_discounts_what_was_already_reserved():
    goal = SimpleNamespace(id=1, planned_monthly_cents=30000, contribution_day=28, target_cents=100000, deadline=date(2027, 2, 1))
    cost = lambda contributed, saved, end=date(2027, 1, 30): planning.planned_goals([goal], contributed, saved, DAY, end)
    assert cost({}, {}) == 60000
    assert cost({(1, date(2026, 12, 1)): 10000}, {1: 10000}) == 50000
    assert cost({}, {1: 95000}) == 5000 and cost({}, {}, date(2027, 3, 30)) == 60000


@fuzz(max_examples=300, deadline=None)
@given(st.integers(-10**7, 10**8), st.dates(date(2026, 1, 1), date(2028, 12, 31)), st.lists(st.tuples(
    st.sampled_from(["expense", "income"]), st.sampled_from(["once", "weekly", "fortnightly", "monthly", "yearly"]),
    st.integers(1, 10**7), st.integers(-40, 90)), max_size=6), st.lists(st.tuples(st.integers(0, 40), st.integers(1, 10**6)), max_size=8))
def test_never_promises_more_than_there_is(available, as_of, plans, spent):
    items = [plan(kind=k, cadence=c, amount_cents=a, first_due=str(as_of + timedelta(days=d)), title=f"Item {i}",
                  category="salario" if k == "income" else "aluguel") for i, (k, c, a, d) in enumerate(plans)]
    entries = [movement(i, cents=c, day=as_of - timedelta(days=d)) for i, (d, c) in enumerate(spent)]
    value = compute(items, entries, available, as_of=as_of, first_day=as_of - timedelta(days=40))
    assert 1 <= value["days"] <= 366 and value["daily_cents"] >= 0
    assert value["daily_cents"] * value["days"] <= max(0, available + value["spent_today_cents"] - value["bills_cents"])
    if value["tomorrow_cents"]:
        assert value["tomorrow_cents"] * (value["days"] - 1) <= available - value["bills_cents"]


# --- through the API

def body(**extra):
    now = planning.today()
    return plan(request_id=str(uuid4()), first_due=str(now + timedelta(days=2)), **extra)


def add(client, headers, **extra):
    data = {**body(), **extra}
    response = client.post("/planned", headers=headers, json=data)
    assert response.status_code == 201, response.text
    return response.json()


def income(client, headers, cents=500000):
    assert client.post("/entries", headers=headers, json={"request_id": str(uuid4()), "kind": "income", "category": "outras_receitas",
                       "amount_cents": cents, "on_date": str(planning.today())}).status_code == 201


def test_bill_lifecycle(client):
    headers, _ = login(client)
    now = planning.today()
    empty = client.get("/outlook", headers=headers).json()
    assert empty["steps"] == {"income": False, "bills": False, "goal": False, "entries": False}
    income(client, headers)
    item = add(client, headers, cadence="once", first_due=str(now))
    before = client.get("/outlook", headers=headers).json()
    assert before["bills_cents"] == 120000 and before["available_cents"] == 500000

    entry = {"request_id": str(uuid4()), "amount_cents": 125000, "on_date": str(now)}
    url = f"/planned/{item['id']}/settle"
    first = client.post(url, headers=headers, json={"due_on": str(now), "status": "paid", "entry": entry})
    again = client.post(url, headers=headers, json={"due_on": str(now), "status": "paid", "entry": entry})
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    paid = client.get("/outlook", headers=headers).json()
    assert paid["bills_cents"] == 0 and paid["available_cents"] == 375000 and paid["spent_today_cents"] == 0
    other = client.post(url, headers=headers, json={"due_on": str(now), "status": "paid", "entry": {**entry, "request_id": str(uuid4())}})
    assert other.status_code == 409

    # Deleting the movement reopens the bill.
    assert client.delete(f"/entries/{first.json()['entry_id']}", headers=headers).status_code == 204
    window = {"start": str(now), "end": str(now + timedelta(days=30))}
    found = client.get("/planned/calendar", headers=headers, params=window).json()["results"]
    assert [v["status"] for v in found] == ["open"]
    assert client.post(url, headers=headers, json={"due_on": str(now + timedelta(days=1)), "status": "paid"}).status_code == 422
    assert client.delete(f"/planned/{item['id']}", headers=headers).status_code == 204
    assert client.get("/planned", headers=headers).json() == []


def test_plans_are_private_encrypted_and_exported(client):
    alice, _ = login(client)
    bob, _ = login(client, "bob@example.com")
    item = add(client, alice, title="Terapia da Alice")
    assert client.get("/planned", headers=bob).json() == []
    for call in (client.put(f"/planned/{item['id']}", headers=bob, json=body()), client.delete(f"/planned/{item['id']}", headers=bob),
                 client.post(f"/planned/{item['id']}/settle", headers=bob, json={"due_on": item["first_due"], "status": "paid"})):
        assert call.status_code == 404
    with SessionLocal() as db:
        assert b"Terapia" not in db.scalar(select(PlannedItem)).protected_data
    cursor, sections = "", {}
    while cursor is not None:
        page = client.get("/privacy/archive", headers=alice, params={"cursor": cursor} if cursor else {}).json()
        sections.setdefault(page["section"], []).extend(page["items"])
        cursor = page["next_cursor"]
    assert sections["planned_items"][0]["data"]["title"] == "Terapia da Alice"


@pytest.mark.parametrize("wrong", [
    {"title": "<b>x</b>"}, {"category": "salario"}, {"amount_cents": 0}, {"cadence": "once", "installments": 3},
    {"installments": 3, "installment_from": 4}, {"first_due": "2099-01-01"}, {"extra": 1},
])
def test_invalid_plans_are_refused(client, wrong):
    headers, _ = login(client)
    assert client.post("/planned", headers=headers, json={**body(), **wrong}).status_code == 422


def test_same_request_twice_creates_one(client):
    headers, _ = login(client)
    data = body()
    assert client.post("/planned", headers=headers, json=data).json()["id"] == client.post("/planned", headers=headers, json=data).json()["id"]
    assert client.post("/planned", headers=headers, json={**data, "title": "Outro"}).status_code == 409


def test_repeated_spending_becomes_a_suggestion_until_it_is_planned(client):
    headers, _ = login(client)
    now = planning.today()
    for weeks in (1, 2, 3, 4):
        assert client.post("/entries", headers=headers, json={"request_id": str(uuid4()), "kind": "expense", "category": "academia",
                           "amount_cents": 3000, "on_date": str(now - timedelta(weeks=weeks)), "context": {"merchant": "Estúdio Movimento"}}).status_code == 201
    found = client.get("/planned/suggestions", headers=headers).json()["results"]
    assert [(v["title"], v["cadence"], v["first_due"]) for v in found] == [("Estúdio Movimento", "weekly", str(now))]
    add(client, headers, title="Estudio movimento", category="academia", amount_cents=3000, cadence="weekly", first_due=str(now))
    assert client.get("/planned/suggestions", headers=headers).json()["results"] == []


def test_bill_reminder_is_scheduled_once_and_cancelled_after_payment(client):
    headers, _ = login(client)
    zone = ZoneInfo("America/Sao_Paulo")
    day = planning.today()
    local = datetime.combine(day, datetime.min.time(), tzinfo=zone).replace(hour=10)
    item = add(client, headers, first_due=str(day + timedelta(days=2)))
    with SessionLocal() as db:
        uid = db.scalar(select(User.id))
        settings = AdvisorSettings(user_id=uid)
        settings.data = n.preferences(db, uid).model_copy(update={"notifications_enabled": True}).model_dump()
        db.add(settings)
        db.commit()
    n.schedule(uid, local)
    n.schedule(uid, local)
    with SessionLocal() as db:
        rows = list(db.scalars(select(Notification)))
        assert len(rows) == 1 and datetime.fromtimestamp(rows[0].due_at, zone) == local.replace(hour=9) + timedelta(days=1)
        pref = n.preferences(db, uid)
        tomorrow = local + timedelta(days=1)
        title, text, screen = n.message_for(db, uid, rows[0].data, pref, tomorrow)
        assert title == "Uma conta vence amanhã" and "R$ 1.200,00" in text.replace("\xa0", " ") and "Aluguel" not in title + text
        assert screen == "plans"
        hidden = n.message_for(db, uid, rows[0].data, pref.model_copy(update={"discreet_notifications": True}), tomorrow)
        assert "R$" not in hidden[1]
    client.post(f"/planned/{item['id']}/settle", headers=headers, json={"due_on": item["first_due"], "status": "skipped"})
    with SessionLocal() as db:
        assert n.message_for(db, uid, {"kind": "bill", "due_on": item["first_due"]}, pref, tomorrow) is None


# --- app failures

def crash(**extra):
    return {"platform": "android", "app_version": "5.2.0", "name": "TypeError", "screen": "home",
            "frames": ["render@bundle:1:2345", "Home@bundle:1:999"], **extra}


def test_failures_are_grouped_and_never_keep_text(client, monkeypatch, capsys):
    for _ in range(3):
        assert client.post("/client-errors", json=crash()).status_code == 204
    leak = crash(name="Pix de R$ 50 para Maria", frames=["maria@example.com", "f@bundle:1:2", "x@/data/user/0/maria:1:1"])
    assert client.post("/client-errors", json=leak).status_code == 204
    assert client.post("/client-errors", json={**crash(), "message": "R$ 50"}).status_code == 422
    with SessionLocal() as db:
        rows = {row.name: row for row in db.scalars(select(ClientError))}
        assert rows["TypeError"].times == 3 and rows["Error"].stack == "f@bundle:1:2"
        assert "aria" not in "".join(row.stack + row.name for row in rows.values())
    sent = []
    monkeypatch.setattr(client_errors.settings, "error_alert_email", "dono@example.com")
    assert client_errors.run(lambda *mail: sent.append(mail)) == 2 and "TypeError na tela home" in sent[0][2]
    assert client_errors.run(lambda *mail: sent.append(mail)) == 0 and len(sent) == 1


def test_failure_reports_are_limited(client):
    codes = [client.post("/client-errors", json=crash()).status_code for _ in range(11)]
    assert codes == [204] * 10 + [429]


def test_erasing_the_account_removes_plans_and_settlements(client):
    from app.identity_changes import erase
    from app.models import PlannedSettlement

    headers, _ = login(client)
    now = str(planning.today())
    item = add(client, headers, cadence="once", first_due=now)
    paid = {"request_id": str(uuid4()), "amount_cents": 1000, "on_date": now}
    assert client.post(f"/planned/{item['id']}/settle", headers=headers, json={"due_on": now, "status": "paid", "entry": paid}).status_code == 200
    with SessionLocal() as db:
        erase(db, db.scalar(select(User.id)))
        db.commit()
        if db.bind.dialect.name == "mysql":  # SQLite does not enforce the cascade in this suite.
            assert db.scalar(select(PlannedItem.id)) is None and db.scalar(select(PlannedSettlement.id)) is None
