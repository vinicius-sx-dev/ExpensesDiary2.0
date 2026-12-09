"""Tenant-scoped exports of recorded financial data and profile."""
import csv
import io
import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.accounts import account_state
from app.db import get_db
from app.finance import enrich_movements, ledger_union, ordered_movements
from app.models import Budget, FinancialAccount, Goal, WeeklyReport
from app.schemas import BudgetRead, GoalRead
from app.security import current_user, limit

router = APIRouter(prefix="/privacy", tags=["Privacidade"])
EXPORT_LIMIT = 10_000


def safe_csv_text(value):
    value = str(value)
    stripped = value.lstrip()
    if (value.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))):
        return "'" + value
    return value


def csv_movements(movements):
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["data", "tipo", "categoria", "centavos", "conta_id", "meta_id", "descricao", "estabelecimento"])
    for row in movements:
        writer.writerow([row["on_date"], row["kind"], safe_csv_text(row["category"]),
                         row["amount_cents"], row["account_id"], row["goal_id"],
                         safe_csv_text(row["description"]), safe_csv_text(row["context"].get("merchant", ""))])
    return "\ufeff" + out.getvalue()


@router.get("/export")
def export_data(format: Literal["json", "csv"] = "json", start: date | None = None,
                end: date | None = None, user=Depends(current_user), db=Depends(get_db)):
    if start and end and end < start:
        raise HTTPException(422, "Intervalo inválido.")
    limit("export", str(user.id), 8, 3600)
    ledger = ledger_union(user.id)
    query = select(ledger)
    if start:
        query = query.where(ledger.c.on_date >= start)
    if end:
        query = query.where(ledger.c.on_date <= end)
    rows = db.execute(ordered_movements(query, ledger).limit(EXPORT_LIMIT + 1)).mappings().all()
    if len(rows) > EXPORT_LIMIT:
        raise HTTPException(413, "Selecione um período de até 10.000 movimentações por exportação.")
    movements = []
    for offset in range(0, len(rows), 500):
        movements.extend(enrich_movements(db, user.id, rows[offset:offset + 500]))
    if format == "csv":
        return {"filename": "expenses-diary.csv", "mime": "text/csv", "content": csv_movements(movements)}
    data = {
        "schema_version": 1, "currency": "BRL",
        "profile": {"name": user.name, "email": user.email},
        "range": {"start": start, "end": end}, "movements": movements,
        "accounts": [{"id": row.id, **account_state(row)} for row in db.scalars(
            select(FinancialAccount).where(FinancialAccount.user_id == user.id).order_by(FinancialAccount.id))],
        "budgets": [BudgetRead.model_validate(row).model_dump(mode="json") for row in db.scalars(
            select(Budget).where(Budget.user_id == user.id).order_by(Budget.month, Budget.id))],
        "goals": [GoalRead.model_validate(row).model_dump(mode="json") for row in db.scalars(
            select(Goal).where(Goal.user_id == user.id).order_by(Goal.id))],
        "saved_reports": [row.data for row in db.scalars(
            select(WeeklyReport).where(WeeklyReport.user_id == user.id).order_by(WeeklyReport.week_start))],
    }
    return {"filename": "expenses-diary.json", "mime": "application/json",
            "content": json.dumps(data, ensure_ascii=False, default=str)}
