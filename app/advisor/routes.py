import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, select

from app.advisor.catalog import CATALOG
from app.advisor.engine import WINDOW_DAYS, goal_state, patterns, scenario
from app.advisor.estimates import STATES, TABLE, estimate_recipe
from app.advisor.humanize import humanize
from app.advisor.prices import RECIPES, RegionalFeed, price_recipe
from app.advisor.suggestions import build
from app.balance import lock_wallet
from app.config import settings
from app.crypto import seal
from app.db import get_db
from app.diagnosis import compare_credit, diagnose
from app.learning_keys import merchant_key
from app.models import (
    Advice,
    AdvisorSettings,
    Entry,
    Goal,
    Notification,
    PurchaseRefund,
    PushDevice,
)
from app.recurrences import detect_recurrences
from app.refunds import credits
from app.reserves import reserve_flows
from app.schemas import today
from app.security import adult_only, current_user, digest, limit

MUNICIPALITIES = json.loads(Path(__file__).with_name("municipalities.json").read_text())

router = APIRouter(prefix="/advisor", tags=["Orientações"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


HOBBIES = Literal["jogos", "leitura", "musica", "cinema", "esportes", "natureza", "culinaria", "arte", "amigos", "familia"]
DIET = Literal["gluten", "lactose", "ovo", "amendoim", "peixe", "vegetariano", "vegano"]
MUTABLE = Literal["fast_food", "subscriptions", "impulse", "beauty", "games", "events"]


class Preferences(Strict):
    municipality: str | None = Field(default=None, pattern=r"^41\d{5}$")
    uf: str | None = Field(default=None, min_length=2, max_length=2)
    hobbies: list[HOBBIES] = Field(default_factory=list, max_length=10)
    restrictions: list[DIET] = Field(default_factory=list, max_length=7)
    monthly_income_cents: int | None = Field(default=None, gt=0, le=10_000_000_000)
    employment: Literal["clt", "servidor", "inss", "autonomo", "outro"] | None = None
    muted: list[MUTABLE] = Field(default_factory=list, max_length=6)
    discreet_notifications: bool = False
    budget_alerts_enabled: bool = True
    notifications_enabled: bool = False
    goal_reminders_enabled: bool = False
    bill_reminders_enabled: bool = True
    bill_days_before: int = Field(default=1, ge=0, le=3)
    guide_hidden: bool = False
    selected_goal_id: int | None = Field(default=None, gt=0)
    timezone: Literal["America/Sao_Paulo"] = "America/Sao_Paulo"
    ai_statement_consent: bool = False
    max_per_week: int = Field(default=2, ge=1, le=2)
    quiet_start: int = Field(default=20, ge=18, le=23)
    quiet_end: int = Field(default=9, ge=6, le=12)

    @field_validator("uf")
    @classmethod
    def known_state(cls, value):
        if value is not None and value not in STATES:
            raise ValueError("Estado inválido")
        return value

    @field_validator("municipality")
    @classmethod
    def in_parana(cls, value):
        if value is not None and value not in MUNICIPALITIES:
            raise ValueError("Município do Paraná inválido")
        return value


class Simulation(Strict):
    goal_id: int = Field(gt=0)
    strategy: Literal["fast_food", "subscriptions", "impulse", "beauty", "tattoo", "travel", "games", "events"]
    recipe_id: str = Field(default="sandwich", max_length=40)
    occurrences_per_month: int = Field(default=1, ge=1, le=30)
    replacement_cents: int | None = Field(default=None, ge=0, le=10_000_000_000)
    humanize: bool = False


def preferences(db, uid):
    row = db.get(AdvisorSettings, uid)
    return Preferences.model_validate(row.data) if row else Preferences()


def owned_goal(db, uid, goal_id):
    goal = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.user_id == uid))
    if goal is None:
        raise HTTPException(404, "Objetivo não encontrado")
    if not goal.target_cents or goal.deadline is None:
        raise HTTPException(409, "Defina o valor e o prazo antes de simular este objetivo.")
    return goal


def inputs(db, uid):
    entries = list(
        db.scalars(
            select(Entry)
            .where(Entry.user_id == uid, Entry.on_date >= today() - timedelta(days=WINDOW_DAYS - 1),
                   ~select(PurchaseRefund.id).where(PurchaseRefund.entry_id == Entry.id).exists())
            .order_by(Entry.id)
            .limit(10001)
        )
    )
    contributions = db.execute(
        select(reserve_flows.goal_id, reserve_flows.on_date, reserve_flows.amount_cents)
        .where(reserve_flows.user_id == uid)
        .limit(10001)
    ).all()
    if len(entries) > 10000 or len(contributions) > 10000:
        raise HTTPException(
            422, "Histórico excede o limite desta análise; nenhuma projeção parcial foi calculada."
        )
    return entries, contributions


@router.get("/recurrences")
def recurrences(user=Depends(current_user), db=Depends(get_db)):
    end = today()
    start = end - timedelta(days=179)
    refunds = select(credits.entry_id, func.sum(credits.amount_cents).label("amount")).where(
        credits.user_id == user.id, credits.on_date <= end,
    ).group_by(credits.entry_id).subquery()
    net = (Entry.amount_cents - func.coalesce(refunds.c.amount, 0)).label("net_cents")
    entries = db.execute(select(
        Entry.merchant_evidence, Entry.account_id, Entry.kind, Entry.category, Entry.on_date, net, Entry.id,
    ).outerjoin(refunds, refunds.c.entry_id == Entry.id).where(
        Entry.user_id == user.id, Entry.on_date.between(start, end),
        Entry.protected_context.is_not(None), net > 0,
    ).order_by(Entry.on_date, Entry.id).limit(10001)).all()
    if len(entries) > 10000:
        raise HTTPException(422, "Histórico excede o limite da análise de recorrências.")
    ids = [row.id for row in entries]
    contexts = {}
    for offset in range(0, len(ids), 500):
        contexts.update({row.id: row.context for row in db.scalars(select(Entry).where(
            Entry.user_id == user.id, Entry.id.in_(ids[offset:offset + 500]),
        ))})
    eligible = (SimpleNamespace(**{**row._mapping, "merchant_evidence": merchant_key(contexts[row.id]["merchant"])}, context=contexts[row.id]) for row in entries
                if row.id in contexts and contexts[row.id].get("merchant"))
    return {"start": start, "end": end, "results": detect_recurrences(eligible)[:50]}


@router.get("/recipes")
def recipes(kind: str | None = Query(default=None, max_length=20), user=Depends(current_user)):
    return {"version": 1, "results": [item for item in CATALOG.values()
                                      if kind is None or item["kind"] == kind]}


@router.get("/regions")
def regions(user=Depends(current_user)):
    return MUNICIPALITIES


@router.get("/preferences", response_model=Preferences)
def read_preferences(user=Depends(current_user), db=Depends(get_db)):
    return preferences(db, user.id)


@router.put("/preferences", response_model=Preferences)
def update_preferences(payload: Preferences, user=Depends(current_user), db=Depends(get_db)):
    if user.minor and payload.ai_statement_consent:
        raise HTTPException(403, "A leitura por IA não está disponível para menores de 18 anos.")
    lock_wallet(db, user.id)
    if payload.selected_goal_id:
        owned_goal(db, user.id, payload.selected_goal_id)
    row = db.get(AdvisorSettings, user.id)
    if row is None:
        row = AdvisorSettings(user_id=user.id)
        db.add(row)
    row.data = payload.model_dump()
    db.execute(
        delete(Notification).where(
            Notification.user_id == user.id, Notification.status == "pending"
        )
    )
    db.commit()
    return payload


@router.get("/patterns")
def detect(goal_id: int = Query(gt=0), user=Depends(current_user), db=Depends(get_db)):
    limit("advisor-read", str(user.id), 12, 60)
    goal = owned_goal(db, user.id, goal_id)
    entries, contributions = inputs(db, user.id)
    return {
        "goal": goal_state(goal, contributions, today()),
        "patterns": patterns(entries, today()),
        "recipes": [{"id": key, "name": r["name"]} for key, r in RECIPES.items()],
        "note": "Padrões observados não provam a causa do déficit. Classificações pessoais podem ser corrigidas nos lançamentos.",
    }


def calculate(db, uid, payload):
    goal = owned_goal(db, uid, payload.goal_id)
    entries, contributions = inputs(db, uid)
    found = next((p for p in patterns(entries, today()) if p["strategy"] == payload.strategy), None)
    if not found:
        raise HTTPException(422, "Histórico insuficiente para este padrão.")
    pref = preferences(db, uid)
    quotes = (
        RegionalFeed().quotes(pref.municipality)
        if payload.strategy == "fast_food" and pref.municipality
        else []
    )
    recipe = {}
    if payload.strategy == "fast_food":
        if payload.recipe_id in CATALOG:
            recipe = estimate_recipe(CATALOG[payload.recipe_id], pref.uf)
        elif payload.recipe_id in RECIPES:
            recipe = price_recipe(payload.recipe_id, quotes, pref.municipality)
        else:
            raise HTTPException(422, "Receita não encontrada.")
    state = goal_state(goal, contributions, today())
    if state["remaining_cents"] == 0:
        raise HTTPException(422, "Objetivo já concluído.")
    return {
        "goal": state,
        "pattern": found,
        "result": scenario(
            goal,
            state,
            found,
            recipe,
            today(),
            payload.occurrences_per_month,
            payload.replacement_cents,
        ),
    }


def suggestions_for(db, uid, pref=None):
    """Works without a goal, a city or previous simulations."""
    pref = pref or preferences(db, uid)
    entries, contributions = inputs(db, uid)
    goal = db.scalar(select(Goal).where(Goal.id == pref.selected_goal_id, Goal.user_id == uid)) if pref.selected_goal_id else None
    usable = goal is not None and bool(goal.target_cents and goal.deadline)
    state = goal_state(goal, contributions, today()) if usable else None
    return build(patterns(entries, today()), pref.model_dump(), today(), goal if usable else None, state)


@router.get("/suggestions")
def suggestions(user=Depends(current_user), db=Depends(get_db)):
    from app.advisor.notifications import ZONE, next_alert, push_ready

    limit("advisor-suggestions", str(user.id), 40, 60)
    pref = preferences(db, user.id)
    now = datetime.now(ZONE)
    result = []
    for item in suggestions_for(db, user.id, pref):
        due = next_alert(item, now, pref)
        result.append({**item, "alert_at": due.isoformat() if due else None})
    return {"results": result, "push_ready": push_ready(), "estimate_reference": TABLE["reference"],
            "sources": [{"name": s["name"], "url": s["url"]} for s in TABLE["sources"]]}


@router.get("/diagnosis")
def diagnosis(user=Depends(current_user), db=Depends(get_db)):
    limit("advisor-read", str(user.id), 12, 60)
    return diagnose(db, user.id, today(), preferences(db, user.id).monthly_income_cents)


class CreditInput(Strict):
    balance_cents: int = Field(gt=0, le=10_000_000_000)
    monthly_percent: float = Field(ge=0, le=50, allow_inf_nan=False)
    months: int = Field(ge=1, le=420)


@router.post("/credit/compare")
def credit(payload: CreditInput, user=Depends(adult_only), db=Depends(get_db)):
    limit("advisor-credit", str(user.id), 30, 3600)
    return compare_credit(payload.balance_cents, payload.monthly_percent, payload.months,
                          preferences(db, user.id).employment)


@router.post("/simulate")
def simulate(payload: Simulation, user=Depends(current_user), db=Depends(get_db)):
    limit("advisor-simulate", str(user.id), 6, 3600)
    limit("advisor-simulate-global", "all", 100, 3600)
    value = calculate(db, user.id, payload)
    if payload.humanize and not user.minor and value["result"]["status"] == "ready":
        limit("ai", str(user.id), 5, 3600)
        limit("ai-global", "all", settings.ai_global_hourly_limit, 3600)
        value["message"] = humanize(value["pattern"], value["result"])
    row = Advice(id=str(uuid4()), user_id=user.id, created_at=int(time.time()))
    row.data = {**value, "input": payload.model_dump()}
    db.add(row)
    db.commit()
    return {"id": row.id, **value}


@router.get("/history")
def history(offset: int = Query(default=0, ge=0), user=Depends(current_user), db=Depends(get_db)):
    return [
        {
            "id": r.id,
            "created_at": r.created_at,
            **{k: v for k, v in r.data.items() if k != "input"},
        }
        for r in db.scalars(
            select(Advice)
            .where(Advice.user_id == user.id)
            .order_by(Advice.created_at.desc(), Advice.id)
            .offset(offset)
            .limit(20)
        )
    ]


@router.delete("/history/{advice_id}", status_code=204)
def remove(advice_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    db.execute(delete(Advice).where(Advice.user_id == user.id, Advice.id == str(advice_id)))
    db.commit()


class Device(Strict):
    token: str = Field(pattern=r"^(ExponentPushToken|ExpoPushToken)\[[A-Za-z0-9_-]{10,200}\]$")


@router.post("/devices", status_code=204)
def register_device(
    payload: Device, request: Request, user=Depends(current_user), db=Depends(get_db)
):
    limit("push-register", str(user.id), 10, 3600)
    lock_wallet(db, user.id)
    if not preferences(db, user.id).notifications_enabled:
        raise HTTPException(409, "Ative os lembretes antes de registrar o aparelho.")
    key = digest("push:" + payload.token)
    row = db.get(PushDevice, key)
    if row is not None and row.user_id != user.id:
        # Do not silently reassign a token guessed by another account.
        raise HTTPException(409, "Aparelho já registrado. Desative os lembretes na conta anterior.")
    if row is None:
        if (
            len(
                list(db.scalars(select(PushDevice.token_hash).where(PushDevice.user_id == user.id)))
            )
            >= 5
        ):
            raise HTTPException(409, "Limite de aparelhos atingido")
        row = PushDevice(token_hash=key, user_id=user.id)
        db.add(row)
    row.session_id = request.state.session_id
    row.protected_token = seal(payload.token, user.id, "push", key)
    db.commit()


@router.delete("/devices", status_code=204)
def unregister_device(request: Request, user=Depends(current_user), db=Depends(get_db)):
    db.execute(
        delete(PushDevice).where(
            PushDevice.user_id == user.id, PushDevice.session_id == request.state.session_id
        )
    )
    db.commit()
