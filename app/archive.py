"""Bounded self-service data export. Explicit allowlists exclude secrets and blind indexes."""

from typing import Any, Callable

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app import models as m
from app.accounts import account_revision, account_state
from app.audit import unpack
from app.crypto import unseal
from app.db import get_db
from app.paging import decode, encode
from app.schemas import BudgetRead, ContributionRead, EntryRead, GoalRead
from app.security import limit, signed_in

router = APIRouter(prefix="/privacy")


def attributes(*names):
    return lambda row: {name: getattr(row, name) for name in names}


def reversal(row):
    return {
        **attributes("id", "on_date", "amount_cents", "refund_id", "transfer_id", "created_at")(
            row
        ),
        "reason": unseal(row.reason, row.user_id, "reversal", row.request_id),
    }


def revision(row):
    return {
        **attributes("entity", "record_id", "occurred_at", "action")(row),
        "before": unpack(row),
    }


# A page contains a single resource. Empty resources still advance the cursor.
RESOURCES: list[tuple[str, type[Any], Callable[[Any],object]]] = [
    ("accounts", m.FinancialAccount, lambda r: {"id": r.id, **account_state(r)}),
    (
        "account_revisions",
        m.AccountRevision,
        lambda r: {"account_id": r.account_id, **account_revision(r)},
    ),
    ("entries", m.Entry, EntryRead.model_validate),
    (
        "transfers",
        m.AccountTransfer,
        attributes("id", "source_id", "destination_id", "amount_cents", "on_date"),
    ),
    ("refunds", m.PurchaseRefund, attributes("id", "entry_id", "amount_cents", "on_date")),
    ("reversals", m.Reversal, reversal),
    ("budgets", m.Budget, BudgetRead.model_validate),
    ("goals", m.Goal, GoalRead.model_validate),
    ("contributions", m.Contribution, ContributionRead.model_validate),
    ("withdrawals", m.GoalWithdrawal, ContributionRead.model_validate),
    ("snapshots", m.WeeklyReport, attributes("week_start", "data")),
    ("revisions", m.Revision, revision),
    ("advice", m.Advice, attributes("created_at", "data")),
    ("notifications", m.Notification, attributes("due_at", "sent_at", "status", "data")),
    ("imports", m.StatementImport, attributes("status", "imported_count", "expires_at")),
    (
        "jobs",
        m.StatementJob,
        attributes("format", "status", "expires_at", "attempts", "error_code"),
    ),
    ("planned_items", m.PlannedItem, attributes("id", "data")),
    ("planned_settlements", m.PlannedSettlement, attributes("item_id", "due_on", "status", "entry_id")),
    ("transfer_receipts", m.TransferImportLink, attributes("transfer_id", "side", "line_index")),
]


@router.get("/archive")
def archive(
    cursor: str | None = Query(None, max_length=240), user=Depends(signed_in), db=Depends(get_db)
):
    return archive_page(db, user, cursor)


def archive_page(db, user, cursor):
    scope = ("archive", user.id)
    if not cursor:
        limit("archive", str(user.id), 8, 3600)
        preferences = db.get(m.AdvisorSettings, user.id)
        return {
            "section": "profile",
            "items": [
                {
                    "name": user.name,
                    "email": user.email,
                    "preferences": preferences.data if preferences else None,
                    "birth_date": profile.data["birth"] if (profile := db.get(m.UserProfile, user.id)) else None,
                    "authorization": {k: v for k, v in link.data.items() if k != "evidence"} if (link := db.scalar(
                        select(m.GuardianLink).where(m.GuardianLink.minor_id == user.id))) else None,
                }
            ],
            "next_cursor": encode(scope, "0:"),
        }
    ix, after = decode(scope, cursor).split(":", 1)
    index = int(ix)
    name, model, serialize = RESOURCES[index]
    count = 20 if name in {"snapshots", "advice", "revisions"} else 500
    q = select(model).where(model.user_id == user.id)
    if after:
        q = q.where(model.id > model.id.type.python_type(after))
    rows = db.scalars(q.order_by(model.id).limit(count + 1)).all()
    if len(rows) > count:
        next_cursor = encode(scope, f"{index}:{rows[count - 1].id}")
    elif index + 1 < len(RESOURCES):
        next_cursor = encode(scope, f"{index + 1}:")
    else:
        next_cursor = None
    return {
        "section": name,
        "items": [serialize(row) for row in rows[:count]],
        "next_cursor": next_cursor,
    }
