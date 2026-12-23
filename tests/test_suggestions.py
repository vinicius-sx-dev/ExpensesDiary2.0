from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_security_finance import login

from app.advisor import notifications as n
from app.advisor.catalog import CATALOG
from app.advisor.estimates import STATES, TABLE, estimate_recipe
from app.advisor.routes import Preferences
from app.advisor.suggestions import ALTERNATIVES, RESTRICTIONS, build, suitable
from app.db import SessionLocal
from app.diagnosis import compare_credit
from app.models import Notification, User
from app.schemas import today


def spend(client, headers, day, cents=4590, category="delivery", merchant="Hamburgueria", **extra):
    response = client.post("/entries", headers=headers, json={
        "request_id": str(uuid4()), "kind": "expense", "category": category, "amount_cents": cents,
        "on_date": str(day), "context": {"merchant": merchant}, **extra})
    assert response.status_code == 201, response.text


def fridays(count=6):
    last = today() - timedelta(days=(today().weekday() - 4) % 7)
    return [last - timedelta(weeks=i) for i in range(count)]


def test_every_recipe_is_priced_in_every_state():
    assert len(STATES) == 27
    for recipe in CATALOG.values():
        values = [estimate_recipe(recipe, uf)["consumed_cents"] for uf in [*STATES, None]]
        assert all(0 < v < 6000 for v in values), recipe["id"]
        assert max(values) == estimate_recipe(recipe, "SP")["consumed_cents"]
        for item in recipe["ingredients"]:
            assert item["name"] in TABLE["items"]


@pytest.mark.parametrize("restriction,forbidden", [
    ("gluten", ("pão", "trigo", "aveia", "macarrão")), ("lactose", ("queijo", "iogurte", "ricota")),
    ("vegetariano", ("carne", "frango", "sardinha")), ("vegano", ("ovo", "queijo", "carne", "frango", "iogurte")),
    ("ovo", ("ovo",)), ("peixe", ("sardinha",)), ("amendoim", ("amendoim",)),
])
def test_restrictions_filter_ingredients(restriction, forbidden):
    kept = [r for r in CATALOG.values() if suitable(r, [restriction])]
    assert kept
    for recipe in kept:
        text = " ".join(i["name"] for i in recipe["ingredients"])
        assert not any(word in text.split() or word in text for word in forbidden), recipe["name"]


def test_all_restrictions_together_never_crash():
    pattern = {"strategy": "fast_food", "average_cents": 5000, "occurrences": 8, "window_days": 84,
               "weekday": 4, "hour": None, "confirmed": False, "merchants": ["Burger"]}
    for week in range(0, 60, 7):
        build([pattern], {"restrictions": list(RESTRICTIONS)}, today() - timedelta(days=week))


def test_friday_suggestion_without_goal_or_state(client):
    headers, _ = login(client)
    for day in fridays():
        spend(client, headers, day)
    data = client.get("/advisor/suggestions", headers=headers).json()
    item = data["results"][0]
    assert item["title"] == "Toda sexta costuma ter lanche ou comida fora"
    assert "hambúrguer" in item["alternative"]["name"].lower()
    assert item["saving_cents"] == 4590 - item["alternative"]["consumed_cents"] > 0
    assert datetime.fromisoformat(item["alert_at"]).weekday() == 4 and "Hamburgueria" not in item["body"]
    client.put("/advisor/preferences", headers=headers, json={"muted": ["fast_food"]})
    assert client.get("/advisor/suggestions", headers=headers).json()["results"] == []
    assert client.put("/advisor/preferences", headers=headers, json={"uf": "XX"}).status_code == 422


def test_games_and_parties_follow_hobbies(client):
    headers, _ = login(client)
    for day in fridays():
        spend(client, headers, day, 12000, "jogos", "Steam")
        spend(client, headers, day - timedelta(days=1), 9000, "eventos", "Balada")
    client.put("/advisor/preferences", headers=headers, json={"hobbies": ["leitura"]})
    found = {i["strategy"]: i for i in client.get("/advisor/suggestions", headers=headers).json()["results"]}
    assert set(found) == {"games", "events"}
    assert found["games"]["alternative"]["id"] == "library-books"
    assert set(ALTERNATIVES) <= {"games", "events", "subscriptions", "beauty", "impulse"}


def test_cheap_habits_and_essentials_stay_quiet(client):
    headers, _ = login(client)
    for day in fridays():
        spend(client, headers, day, 300)
        spend(client, headers, day, 9000, "eventos", essential=True)
    assert client.get("/advisor/suggestions", headers=headers).json()["results"] == []


def test_alerts_are_created_without_simulation_and_recomputed(client):
    headers, _ = login(client)
    for day in fridays():
        spend(client, headers, day)
    client.post("/budgets", headers=headers, json={"month": str(today().replace(day=1)), "category": "total", "limit_cents": 100})
    client.put("/advisor/preferences", headers=headers, json={"notifications_enabled": True})
    with SessionLocal() as db:
        uid = db.scalar(select(User.id))
    now = datetime.combine(today(), datetime.min.time(), tzinfo=n.ZONE).replace(hour=10)
    n.schedule(uid, now)
    n.schedule(uid, now)
    with SessionLocal() as db:
        rows = db.scalars(select(Notification)).all()
        kinds = sorted(r.data["kind"] for r in rows)
        has_spending = any(d.month == today().month for d in fridays())
        assert kinds == (["budget", "habit"] if has_spending else ["habit"])
        habit = next(r for r in rows if r.data["kind"] == "habit")
        due = datetime.fromtimestamp(habit.due_at, n.ZONE)
        title, body, screen = n.message_for(db, uid, habit.data, Preferences(), due)
        assert "sexta" in title and "R$ 45,90" in body and screen == "advisor"
        _, discreet, _ = n.message_for(db, uid, habit.data, Preferences(discreet_notifications=True), due)
        assert "R$" not in discreet
        assert n.message_for(db, uid, habit.data, Preferences(muted=["fast_food"]), due) is None
        assert n.message_for(db, uid, habit.data, Preferences(), due + timedelta(days=1)) is None


def test_diagnosis_findings_and_isolation(client):
    headers, _ = login(client)
    other, _ = login(client, "outra@example.com")
    spend(client, headers, today(), 60000, "roupas")
    spend(client, headers, today(), 50000, "dividas")
    spend(client, headers, today(), 5000, "juros")
    client.put("/advisor/preferences", headers=headers, json={"monthly_income_cents": 100000})
    codes = [f["code"] for f in client.get("/advisor/diagnosis", headers=headers).json()["findings"]]
    assert {"deficit", "debt_load", "interest", "concentration", "reserve"} <= set(codes)
    assert codes[0] in {"deficit", "debt_load", "interest"}
    assert [f["code"] for f in client.get("/advisor/diagnosis", headers=other).json()["findings"]] == ["no_data"]


def test_credit_comparison_math_and_eligibility(client):
    result = compare_credit(1_000_000, 6.54, 24, "clt")
    payroll = result["options"][0]
    # Independent formula: PV * i / (1 - (1 + i) ** -n)
    expected = 1_000_000 * 0.037 / (1 - 1.037 ** -24)
    assert payroll["modality"] == "payroll_private" and abs(payroll["installment_cents"] - expected) <= 1
    assert payroll["cheaper"] and payroll["total_difference_cents"] == payroll["monthly_difference_cents"] * 24
    assert [o["modality"] for o in compare_credit(1000, 0, 3, "autonomo")["options"]] == ["personal"]
    assert not compare_credit(1_000_000, 1.0, 12, "inss")["options"][0]["cheaper"]
    headers, _ = login(client)
    assert client.post("/advisor/credit/compare", headers=headers, json={
        "balance_cents": 1000, "monthly_percent": 99.0, "months": 2}).status_code == 422
