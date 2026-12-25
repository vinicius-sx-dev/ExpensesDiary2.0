"""Bills, expected income and how much can be spent per day until the next receipt.

Only what was recorded counts as money available. Expected income is shown apart, never mixed in.
A bill leaves the calculation when it is settled or when a recorded movement clearly pays it.
"""

import re
import unicodedata
from calendar import monthrange
from datetime import date, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.accounts import owned_account
from app.balance import balance_at, lock_wallet
from app.categories import EXPENSE_CATEGORIES, INCOME_CATEGORIES, UNCATEGORIZED
from app.db import get_db
from app.ingestion import make_entry
from app.models import Entry, Goal, PlannedItem, PlannedSettlement
from app.reserves import reserve_flows
from app.schemas import Money, Strict, today
from app.security import current_user, limit

router = APIRouter(tags=["Planejamento"])
MAX_ITEMS = 100
LOOKBACK = 31  # An older unpaid bill was forgotten in the app, not necessarily in life.
PACE_DAYS = 28
STEP = {"weekly": 7, "fortnightly": 14}
MONTHS = {"monthly": 1, "yearly": 12}
# Equal categories are not evidence when the category says nothing about the purchase.
VAGUE = {*UNCATEGORIZED.values(), "outros", "outras_receitas", "mercado", "restaurante", "delivery"}
# Fixed costs do not belong to the daily rhythm.
FIXED = {"aluguel", "condominio", "energia", "agua", "gas", "internet", "mensalidade", "plano_saude", "creche",
         "seguros", "seguro_veiculo", "impostos", "dividas", "telefonia", "juros"}


class PlannedInput(Strict):
    request_id: UUID
    kind: Literal["expense", "income"]
    title: str = Field(min_length=2, max_length=80)
    category: str
    amount_cents: Money
    cadence: Literal["once", "weekly", "fortnightly", "monthly", "yearly"]
    first_due: date
    installments: int | None = Field(default=None, strict=True, ge=2, le=480)
    installment_from: int = Field(default=1, strict=True, ge=1, le=480)

    @model_validator(mode="after")
    def valid(self):
        self.title = self.title.strip()
        if len(self.title) < 2 or re.search(r"[<>\x00-\x1f]", self.title):
            raise ValueError("Nome inválido")
        if self.category not in (EXPENSE_CATEGORIES if self.kind == "expense" else INCOME_CATEGORIES):
            raise ValueError("Categoria incompatível")
        if not date(2000, 1, 1) <= self.first_due <= today() + timedelta(days=5 * 366):
            raise ValueError("Data inválida")
        if self.installments and (self.cadence == "once" or self.installment_from > self.installments):
            raise ValueError("Parcelas inválidas")
        return self


class SettlementEntry(Strict):
    request_id: UUID
    amount_cents: Money
    on_date: date
    payment_method: Literal["pix", "debit", "credit", "cash", "transfer", "other"] = "pix"
    account_id: int | None = Field(default=None, gt=0, strict=True)

    @model_validator(mode="after")
    def past(self):
        if not date(2000, 1, 1) <= self.on_date <= today():
            raise ValueError("Data inválida")
        return self


class Settlement(Strict):
    due_on: date
    status: Literal["paid", "skipped", "open"]
    entry: SettlementEntry | None = None


def due_dates(item, start, end):
    """Dates of one item inside the interval, with the installment number when there is one."""
    first = date.fromisoformat(item["first_due"])
    cadence, total = item["cadence"], item.get("installments")
    count = 1 if cadence == "once" else total - item.get("installment_from", 1) + 1 if total else None
    index = 0
    if start > first and cadence in STEP:
        index = (start - first).days // STEP[cadence]
    elif start > first and cadence in MONTHS:
        index = max(0, ((start.year - first.year) * 12 + start.month - first.month) // MONTHS[cadence] - 1)
    while count is None or index < count:
        if cadence in MONTHS:
            year, month = divmod(first.year * 12 + first.month - 1 + index * MONTHS[cadence], 12)
            day = date(year, month + 1, min(first.day, monthrange(year, month + 1)[1]))
        else:
            day = first + timedelta(days=index * STEP.get(cadence, 0))
        if day > end:
            return
        if day >= start:
            yield day, item.get("installment_from", 1) + index if total else None
        index += 1


def words(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().casefold()
    return {word for word in re.findall(r"[a-z0-9]+", plain) if len(word) >= 4}


def evidence(item, due, entry, names):
    """How strongly a movement looks like the payment of this bill; None when it does not."""
    distance = abs((entry.on_date - due).days)
    reach = 3 if item["cadence"] == "weekly" else 5 if item["cadence"] == "fortnightly" else 7
    if entry.kind != item["kind"] or distance > reach:
        return None
    difference = abs(entry.amount_cents - item["amount_cents"]) / item["amount_cents"]
    same = entry.category == item["category"]
    if words(item["title"]) & names and difference <= 0.4:
        return 0, difference, distance
    if same and difference <= (0.25 if entry.category not in VAGUE else 0):
        return 1, difference, distance
    return None


def ledger_names(entries):
    return {row.id: words((row.context.get("merchant") or "") + " " + (row.description or "")) for row in entries}


def occurrences(items, settlements, entries, start, end):
    """Every due date in the interval and whether it is still open. Pure and deterministic."""
    linked = {row.entry_id for row in settlements if row.entry_id}
    settled = {(row.item_id, row.due_on): row for row in settlements}
    free = {row.id: row for row in entries if row.id not in linked}
    by_id = {row.id: row for row in entries}
    names = ledger_names(free.values())
    result, pending = [], []
    for row_id, item in items:
        for due, number in due_dates(item, start, end):
            found = settled.get((row_id, due))
            value = {"item_id": row_id, "due_on": due, "title": item["title"], "kind": item["kind"],
                     "category": item["category"], "amount_cents": item["amount_cents"], "cadence": item["cadence"],
                     "installment": number, "installments": item.get("installments"),
                     "status": found.status if found else "open", "automatic": False, "entry_id": None,
                     "paid_cents": None, "paid_on": None}
            if found and found.entry_id in by_id:
                entry = by_id[found.entry_id]
                value.update(entry_id=entry.id, paid_cents=entry.amount_cents, paid_on=entry.on_date)
            result.append(value)
            if not found:
                for entry in free.values():
                    score = evidence(item, due, entry, names[entry.id])
                    if score:
                        pending.append((score, due, row_id, entry.id, value))
    used = set()
    for _, _, _, entry_id, value in sorted(pending, key=lambda p: p[:4]):
        if value["status"] == "open" and entry_id not in used:
            used.add(entry_id)
            entry = by_id[entry_id]
            value.update(status="paid", automatic=True, entry_id=entry_id, paid_cents=entry.amount_cents,
                         paid_on=entry.on_date)
    return sorted(result, key=lambda v: (v["due_on"], v["kind"], v["title"], v["item_id"]))


def load(db, uid, start, end):
    rows = list(db.scalars(select(PlannedItem).where(PlannedItem.user_id == uid).order_by(PlannedItem.id)))
    items = [(row.id, row.data) for row in rows]
    settlements = list(db.scalars(select(PlannedSettlement).where(PlannedSettlement.user_id == uid)))
    entries = list(db.scalars(select(Entry).where(
        Entry.user_id == uid, Entry.on_date.between(start - timedelta(days=7), end + timedelta(days=7)),
    ).order_by(Entry.on_date, Entry.id).limit(5001)))
    if len(entries) > 5000:
        raise HTTPException(422, "Há lançamentos demais neste período para calcular as contas.")
    return items, settlements, entries


def month_end(day):
    return day.replace(day=monthrange(day.year, day.month)[1])


def monthly_weight(item):
    return item["amount_cents"] * {"weekly": 4, "fortnightly": 2, "yearly": 1 / 12}.get(item["cadence"], 1)


def planned_goals(goals, contributed, saved, start, end):
    """Monthly amounts the owner promised to reserve and has not reserved yet."""
    total = 0
    for goal in goals:
        monthly, target = goal.planned_monthly_cents or 0, goal.target_cents
        if not monthly:
            continue
        left = max(0, target - saved.get(goal.id, 0)) if target else None
        month = start.replace(day=1)
        while month <= end:
            day = month.replace(day=goal.contribution_day or 1)
            if start <= day <= end and not (goal.deadline and day > goal.deadline):
                value = max(0, monthly - contributed.get((goal.id, month), 0))
                if left is not None:
                    value = min(value, left)
                    left -= value
                total += value
            month = (month + timedelta(days=32)).replace(day=1)
    return total


def calculate(as_of, available, found, goals_cost, items, entries, first_day):
    """All amounts in cents. `found` covers the lookback and the months ahead."""
    def open_between(kind, start, end):
        return [v for v in found if v["kind"] == kind and v["status"] == "open" and start <= v["due_on"] <= end]

    incomes = {row_id: item for row_id, item in items if item["kind"] == "income"}
    ahead = open_between("income", as_of + timedelta(days=1), date.max)
    late = open_between("income", as_of - timedelta(days=5), as_of)
    alive = {v["item_id"] for v in ahead + late}
    main_id = max(sorted(alive), key=lambda i: monthly_weight(incomes[i]), default=None)
    following = [v for v in ahead if v["item_id"] == main_id]
    waiting = next((v for v in late if v["item_id"] == main_id), None)
    receipt = waiting or next(iter(following), None)
    if following:
        until = following[0]["due_on"] - timedelta(days=1)
    else:
        until = month_end(as_of)
    days = (until - as_of).days + 1

    bills = open_between("expense", as_of - timedelta(days=LOOKBACK), until)
    committed = sum(v["amount_cents"] for v in bills) + goals_cost(as_of, until)
    paid = {v["entry_id"] for v in found if v["entry_id"]}
    spent = sum(e.amount_cents for e in entries if e.kind == "expense" and e.on_date == as_of and e.id not in paid)
    free = available - committed
    daily = max(0, free + spent) // days
    other = sum(v["amount_cents"] for v in open_between("income", as_of - timedelta(days=5), until)
                if v["item_id"] != main_id)
    result: dict[str, Any] = {
        "as_of": as_of, "until": until, "days": days, "basis": "income" if following else "month",
        "available_cents": available, "bills_cents": sum(v["amount_cents"] for v in bills), "bills_count": len(bills),
        "overdue_count": sum(v["due_on"] < as_of for v in bills), "goals_cents": goals_cost(as_of, until),
        "spent_today_cents": spent, "daily_cents": daily, "today_left_cents": daily - spent,
        "tomorrow_cents": max(0, free) // (days - 1) if days > 1 else None, "short_cents": max(0, -free),
        "income": receipt and {**{k: receipt[k] for k in ("item_id", "title", "due_on", "amount_cents")},
                               "late": receipt is waiting},
        "expected_cents": other, "expected_daily_cents": max(0, free + spent + other) // days if other else None,
        "after_income": None, "pace": None,
    }
    if receipt:
        if waiting:
            start, end = as_of, until
            money = free + spent + waiting["amount_cents"]
        else:
            start = receipt["due_on"]
            end = following[1]["due_on"] - timedelta(days=1) if len(following) > 1 else month_end(start)
            money = (receipt["amount_cents"] - max(0, -free) - goals_cost(start, end)
                     - sum(v["amount_cents"] for v in open_between("expense", start, end)))
        result["after_income"] = {"from": start, "until": end, "amount_cents": receipt["amount_cents"],
                                  "daily_cents": max(0, money) // ((end - start).days + 1)}
    window = min(PACE_DAYS, (as_of - first_day).days) if first_day else 0
    if window >= 14:
        since = as_of - timedelta(days=window)
        usual = [e for e in entries if e.kind == "expense" and since <= e.on_date < as_of
                 and e.id not in paid and e.category not in FIXED]
        if len({e.on_date for e in usual}) >= 5:
            rhythm = sum(e.amount_cents for e in usual) // window
            ends = free + min(0, spent - rhythm) - rhythm * (days - 1)
            result["pace"] = {
                "daily_cents": rhythm, "ends_cents": ends, "window_days": window,
                "runs_out_on": as_of + timedelta(days=max(0, free) // rhythm) if ends < 0 and rhythm else None}
    return result


def outlook_for(db, uid, as_of):
    start, end = as_of - timedelta(days=LOOKBACK + 4), as_of + timedelta(days=100)
    items, settlements, entries = load(db, uid, start, end)
    found = occurrences(items, settlements, entries, start, end)
    goals = list(db.scalars(select(Goal).where(Goal.user_id == uid).order_by(Goal.id).limit(200)))
    contributed: dict[tuple[int, date], int] = {}
    saved: dict[int, int] = {}
    if any(goal.planned_monthly_cents for goal in goals):
        flows = db.execute(select(reserve_flows.goal_id, reserve_flows.on_date, reserve_flows.amount_cents).where(
            reserve_flows.user_id == uid, reserve_flows.on_date <= as_of))
        for goal_id, day, cents in flows:
            saved[goal_id] = saved.get(goal_id, 0) + int(cents)
            if cents > 0:
                key = (goal_id, day.replace(day=1))
                contributed[key] = contributed.get(key, 0) + int(cents)
    first_day = db.scalar(select(func.min(Entry.on_date)).where(Entry.user_id == uid))
    value = calculate(as_of, balance_at(db, uid, as_of)["available_cents"], found,
                      lambda a, b: planned_goals(goals, contributed, saved, a, b), items, entries, first_day)
    kinds = {item["kind"] for _, item in items}
    value["steps"] = {"income": "income" in kinds, "bills": "expense" in kinds, "goal": bool(goals),
                      "entries": first_day is not None}
    return value


@router.get("/outlook")
def outlook(user=Depends(current_user), db=Depends(get_db)):
    from app.advisor.routes import preferences

    limit("outlook", str(user.id), 120, 60)
    return {**outlook_for(db, user.id, today()), "guide_hidden": preferences(db, user.id).guide_hidden}


@router.get("/planned")
def planned(user=Depends(current_user), db=Depends(get_db)):
    return [{"id": row.id, "request_id": row.request_id, **row.data} for row in db.scalars(
        select(PlannedItem).where(PlannedItem.user_id == user.id).order_by(PlannedItem.id))]


@router.get("/planned/calendar")
def calendar(start: date = Query(), end: date = Query(), user=Depends(current_user), db=Depends(get_db)):
    from app.advisor.notifications import push_ready

    now = today()
    if not (timedelta(0) <= end - start <= timedelta(days=62) and now - timedelta(days=800) <= start
            and end <= now + timedelta(days=800)):
        raise HTTPException(422, "Escolha um período de até dois meses.")
    # Always the same margin, so that a payment is attached to the same bill in every screen.
    begin, finish = start - timedelta(days=LOOKBACK + 4), end + timedelta(days=8)
    items, settlements, entries = load(db, user.id, begin, finish)
    found = occurrences(items, settlements, entries, begin, finish)
    return {"today": now, "push_ready": push_ready(), "results": [v for v in found if start <= v["due_on"] <= end]}


@router.get("/planned/suggestions")
def suggestions(user=Depends(current_user), db=Depends(get_db)):
    """Repeated movements that are not in the plan yet. Nothing is planned without a confirmation."""
    from app.advisor.routes import recurrences

    now = today()
    known = [row.data for row in db.scalars(select(PlannedItem).where(PlannedItem.user_id == user.id))]
    result = []
    for item in recurrences(user, db)["results"]:
        gap = {"monthly": 31, "fortnightly": 14, "weekly": 7}[item["cadence"]]
        if now - item["last_date"] > timedelta(days=gap + 10):
            continue  # Already stopped.
        if any(k["kind"] == item["kind"] and words(k["title"]) & words(item["merchant"]) for k in known):
            continue
        base = {"cadence": item["cadence"], "first_due": item["last_date"].isoformat()}
        following = next(due_dates(base, max(now, item["last_date"] + timedelta(days=1)), now + timedelta(days=62)))
        result.append({"title": item["merchant"][:80], "kind": item["kind"], "category": item["category"],
                       "cadence": item["cadence"], "amount_cents": item["median_cents"], "first_due": following[0],
                       "occurrences": item["occurrences"]})
    return {"results": result[:12]}


def content(payload):
    return payload.model_dump(mode="json", exclude={"request_id"})


def owned_item(db, uid, item_id):
    row = db.scalar(select(PlannedItem).where(PlannedItem.id == item_id, PlannedItem.user_id == uid).with_for_update())
    if row is None:
        raise HTTPException(404, "Conta não encontrada.")
    return row


@router.post("/planned", status_code=201)
def create(payload: PlannedInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    key, data = str(payload.request_id), content(payload)
    row = db.scalar(select(PlannedItem).where(PlannedItem.user_id == user.id, PlannedItem.request_id == key))
    if row:
        if row.data != data:
            raise HTTPException(409, "Identificador já utilizado.")
        return {"id": row.id, "request_id": key, **data}
    if db.scalar(select(func.count()).select_from(PlannedItem).where(PlannedItem.user_id == user.id)) >= MAX_ITEMS:
        raise HTTPException(409, "Limite de 100 contas atingido. Exclua as que já terminaram.")
    row = PlannedItem(user_id=user.id, request_id=key)
    row.data = data
    db.add(row)
    db.commit()
    return {"id": row.id, "request_id": key, **data}


@router.put("/planned/{item_id}")
def update(item_id: int, payload: PlannedInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned_item(db, user.id, item_id)
    if str(payload.request_id) != row.request_id:
        raise HTTPException(409, "Identificador imutável.")
    row.data = content(payload)
    db.commit()
    return {"id": row.id, "request_id": row.request_id, **row.data}


@router.delete("/planned/{item_id}", status_code=204)
def remove(item_id: int, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned_item(db, user.id, item_id)
    for settlement in db.scalars(select(PlannedSettlement).where(PlannedSettlement.item_id == row.id)):
        db.delete(settlement)
    db.flush()
    db.delete(row)  # Recorded movements stay in the diary.
    db.commit()


@router.post("/planned/{item_id}/settle")
def settle(item_id: int, payload: Settlement, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned_item(db, user.id, item_id)
    item = row.data
    if next(due_dates(item, payload.due_on, payload.due_on), None) is None:
        raise HTTPException(422, "Esta conta não vence nesta data.")
    if payload.entry and payload.status != "paid":
        raise HTTPException(422, "Só um pagamento pode registrar um lançamento.")
    found = db.scalar(select(PlannedSettlement).where(
        PlannedSettlement.item_id == row.id, PlannedSettlement.due_on == payload.due_on).with_for_update())
    entry = None
    if payload.entry:
        key = str(payload.entry.request_id)
        entry = db.scalar(select(Entry).where(Entry.user_id == user.id, Entry.request_id == key))
        if entry and not (found and found.entry_id == entry.id):
            raise HTTPException(409, "Identificador já utilizado.")
        if entry is None:
            if found and found.entry_id:
                raise HTTPException(409, "Este pagamento já foi registrado.")
            if payload.entry.account_id is not None:
                owned_account(db, user.id, payload.entry.account_id, active=True)
            entry = make_entry(user_id=user.id, source="manual", request_id=key, kind=item["kind"],
                               category=item["category"], amount_cents=payload.entry.amount_cents,
                               on_date=payload.entry.on_date, description=item["title"],
                               payment_method=payload.entry.payment_method, account_id=payload.entry.account_id)
            db.add(entry)
            db.flush()
    if found is None:
        found = PlannedSettlement(user_id=user.id, item_id=row.id, due_on=payload.due_on)
        db.add(found)
    found.status, found.entry_id = payload.status, entry.id if entry else None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Registro duplicado ou conflitante") from None
    return {"status": payload.status, "entry_id": found.entry_id}
