from datetime import date
from typing import Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, delete, func, literal, or_, select, union_all
from sqlalchemy.exc import IntegrityError

from app.accounts import owned_account
from app.balance import ensure_funded, lock_wallet, protect_past_contributions
from app.categories import catalog
from app.db import get_db
from app.ingestion import make_entry, normalized_context
from app.learning_keys import merchant_digest, merchant_key
from app.models import (
    AccountTransfer,
    Budget,
    Contribution,
    Entry,
    FinancialAccount,
    Goal,
    GoalWithdrawal,
    PlannedSettlement,
    PurchaseRefund,
    Reversal,
    User,
)
from app.paging import decode, encode, page
from app.refunds import owned, peak_credit, record_refund
from app.reserves import protect_reserve, reserve_flows
from app.schemas import (
    BudgetInput,
    BudgetRead,
    ContributionInput,
    ContributionRead,
    EntryInput,
    EntryRead,
    GoalInput,
    GoalRead,
    MovementRead,
    RefundInput,
    Strict,
    today,
)
from app.security import current_user

router = APIRouter(tags=["Finanças"], dependencies=[Depends(current_user)])


def save(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Registro duplicado ou conflitante")


def values(payload):
    data = payload.model_dump()
    if data.get("essential"):
        data["essential_reviewed"] = True
    if "request_id" in data:
        data["request_id"] = str(data["request_id"])
    if "context" in data:
        context = data.pop("context")
        data["context"] = context  # bind ciphertext only after immutable request_id
    return data


@router.get("/categories")
def categories():
    return catalog()


@router.get("/entries", response_model=list[EntryRead])
def entries(
    start: date | None = None,
    end: date | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user=Depends(current_user),
    db=Depends(get_db),
):
    if start and end and start > end:
        raise HTTPException(422, "Intervalo inválido")
    q = select(Entry).where(Entry.user_id == user.id)
    if start:
        q = q.where(Entry.on_date >= start)
    if end:
        q = q.where(Entry.on_date <= end)
    return db.scalars(
        q.order_by(Entry.on_date.desc(), Entry.id.desc()).offset(offset).limit(limit)
    ).all()


@router.post("/entries", response_model=EntryRead, status_code=201)
def add_entry(payload: EntryInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    data = values(payload)
    data["context"] = normalized_context(data["context"], payload.on_date, "manual")
    existing = db.scalar(
        select(Entry).where(Entry.user_id == user.id, Entry.request_id == data["request_id"]).with_for_update()
    )
    if existing:
        if any(getattr(existing, k) != v for k, v in data.items()):
            raise HTTPException(409, "Identificador já utilizado")
        return existing
    if payload.account_id is not None:
        owned_account(db, user.id, payload.account_id, active=True)
    raw_context = payload.context.model_dump()
    data.pop("context")
    row = make_entry(user_id=user.id, source="manual", context=raw_context, **data)
    db.add(row)
    save(db)
    return row


@router.put("/entries/{item_id}", response_model=EntryRead)
def edit_entry(item_id: int, payload: EntryInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned(db, Entry, item_id, user.id)
    if str(payload.request_id) != row.request_id:
        raise HTTPException(409, "Identificador imutável")
    data = values(payload)
    if payload.account_id is not None:
        owned_account(db, user.id, payload.account_id, active=payload.account_id != row.account_id)
    if "account_id" not in payload.model_fields_set:
        data.pop("account_id")
    data["context"] = normalized_context(data["context"], payload.on_date, row.context.get("source", "manual"))
    previous = row.context
    reviewed = (previous.get("classification_reviewed") is True or previous.get("source") == "manual"
                or payload.category != row.category or payload.kind != row.kind)
    data["context"]["classification_reviewed"] = reviewed
    protect_past_contributions(db, user.id, row, payload)
    refunded, first_credit = peak_credit(db,row)
    if first_credit is not None and (payload.kind != "expense" or payload.amount_cents < refunded or payload.on_date > first_credit
                     or data.get("account_id", row.account_id) != row.account_id):
        raise HTTPException(409, "A alteração é incompatível com estornos vinculados.")
    for k, v in data.items():
        setattr(row, k, v)
    save(db)
    return row


@router.delete("/entries/{item_id}", status_code=204)
def delete_entry(item_id: int, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned(db, Entry, item_id, user.id)
    if db.scalar(select(PurchaseRefund.id).where(PurchaseRefund.entry_id == row.id).limit(1)):
        raise HTTPException(409, "A compra possui estornos vinculados.")
    protect_past_contributions(db, user.id, row)
    db.execute(delete(PlannedSettlement).where(PlannedSettlement.entry_id == row.id))
    db.delete(row)
    save(db)


@router.post("/entries/{item_id}/refunds", status_code=201)
def refund(item_id: int, payload: RefundInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = record_refund(db, user.id, item_id, payload)
    save(db)
    return {"id": row.id, **values(payload)}


@router.get("/budgets", response_model=list[BudgetRead])
def budgets(month: date, user=Depends(current_user), db=Depends(get_db)):
    if month.day != 1:
        raise HTTPException(422, "Informe o primeiro dia do mês.")
    return db.scalars(
        select(Budget).where(Budget.user_id == user.id, Budget.month == month).order_by(Budget.id)
    ).all()


@router.post("/budgets", response_model=BudgetRead, status_code=201)
def add_budget(payload: BudgetInput, user=Depends(current_user), db=Depends(get_db)):
    row = Budget(user_id=user.id, **values(payload))
    db.add(row)
    save(db)
    return row


@router.put("/budgets/{item_id}", response_model=BudgetRead)
def edit_budget(item_id: int, payload: BudgetInput, user=Depends(current_user), db=Depends(get_db)):
    row = owned(db, Budget, item_id, user.id)
    for k, v in values(payload).items():
        setattr(row, k, v)
    save(db)
    return row


@router.delete("/budgets/{item_id}", status_code=204)
def delete_budget(item_id: int, user=Depends(current_user), db=Depends(get_db)):
    db.delete(owned(db, Budget, item_id, user.id))
    save(db)


@router.get("/goals", response_model=list[GoalRead])
def goals(offset: int = Query(0, ge=0), include_planning: bool = False,
          user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(Goal).where(Goal.user_id == user.id).order_by(Goal.id)).all()
    if not include_planning:
        return [row for row in rows if row.deadline is not None and row.target_cents][offset:offset + 100]
    return with_totals(db,user.id,rows[offset:offset + 100])


def with_totals(db,uid,rows):
    totals = dict(db.execute(
        select(reserve_flows.goal_id, func.sum(reserve_flows.amount_cents))
        .where(reserve_flows.user_id == uid, reserve_flows.on_date <= today())
        .group_by(reserve_flows.goal_id)
    ).all())
    return [GoalRead.model_validate(row).model_copy(update={"saved_cents": int(totals.get(row.id, 0))})
            for row in rows]


@router.post("/goals", response_model=GoalRead, status_code=201)
def add_goal(payload: GoalInput, user=Depends(current_user), db=Depends(get_db)):
    if payload.deadline is not None and payload.deadline < today():
        raise HTTPException(422, "Prazo deve ser hoje ou futuro.")
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    if len(db.scalars(select(Goal.id).where(Goal.user_id == user.id).with_for_update()).all()) >= 100:
        raise HTTPException(409, "Limite de 100 objetivos atingido")
    row = Goal(user_id=user.id, **values(payload))
    db.add(row)
    save(db)
    return row


@router.put("/goals/{item_id}", response_model=GoalRead)
def edit_goal(item_id: int, payload: GoalInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned(db, Goal, item_id, user.id)
    if payload.deadline is not None and payload.deadline != row.deadline and payload.deadline < today():
        raise HTTPException(422, "Prazo deve ser hoje ou futuro.")
    for k, v in values(payload).items():
        setattr(row, k, v)
    save(db)
    return row


@router.delete("/goals/{item_id}", status_code=204)
def delete_goal(item_id: int, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned(db, Goal, item_id, user.id)
    if db.scalar(select(GoalWithdrawal.id).where(GoalWithdrawal.goal_id == row.id).limit(1)):
        raise HTTPException(409, "A meta possui histórico de resgates.")
    if db.scalar(select(Contribution.id).where(Contribution.goal_id == row.id).limit(1)):
        raise HTTPException(409, "Remova os aportes antes de excluir a meta")
    db.delete(row)
    save(db)


@router.get("/goals/{item_id}/contributions", response_model=list[ContributionRead])
def contributions(
    item_id: int, offset: int = Query(0, ge=0), user=Depends(current_user), db=Depends(get_db)
):
    owned(db, Goal, item_id, user.id)
    return db.scalars(
        select(Contribution)
        .where(Contribution.user_id == user.id, Contribution.goal_id == item_id)
        .order_by(Contribution.on_date.desc(), Contribution.id.desc())
        .offset(offset)
        .limit(100)
    ).all()


@router.post("/goals/{item_id}/contributions", response_model=ContributionRead, status_code=201)
def contribute(
    item_id: int, payload: ContributionInput, user=Depends(current_user), db=Depends(get_db)
):
    lock_wallet(db, user.id)
    owned(db, Goal, item_id, user.id)
    data = values(payload)
    existing = db.scalar(
        select(Contribution).where(
            Contribution.user_id == user.id, Contribution.request_id == data["request_id"]
        ).with_for_update()
    )
    if existing:
        if existing.goal_id != item_id or any(getattr(existing, k) != v for k, v in data.items()):
            raise HTTPException(409, "Identificador já utilizado")
        return existing
    ensure_funded(db, user.id, payload.on_date, payload.amount_cents)
    if payload.account_id is not None:
        owned_account(db, user.id, payload.account_id, active=True)
    data["allocation"] = "account" if payload.account_id is not None else "wallet"
    row = Contribution(user_id=user.id, goal_id=item_id, **data)
    db.add(row)
    save(db)
    return row


@router.delete("/contributions/{item_id}", status_code=204)
def delete_contribution(item_id: int, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = owned(db, Contribution, item_id, user.id)
    protect_reserve(db, user.id, row.goal_id, row.on_date, row.amount_cents, row.account_id)
    db.delete(row)
    save(db)


@router.post("/goals/{item_id}/withdrawals", response_model=ContributionRead, status_code=201)
def withdraw(item_id: int, payload: ContributionInput, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    owned(db, Goal, item_id, user.id)
    data = values(payload)
    existing = db.scalar(select(GoalWithdrawal).where(
        GoalWithdrawal.user_id == user.id, GoalWithdrawal.request_id == data["request_id"],
    ).with_for_update())
    if existing:
        if existing.goal_id != item_id or any(getattr(existing, key) != value for key, value in data.items()):
            raise HTTPException(409, "Identificador já utilizado")
        return existing
    protect_reserve(db, user.id, item_id, payload.on_date, payload.amount_cents, payload.account_id)
    if payload.account_id is not None:
        owned_account(db, user.id, payload.account_id, active=False)
    data["allocation"] = "account" if payload.account_id is not None else "wallet"
    row = GoalWithdrawal(user_id=user.id, goal_id=item_id, **data)
    db.add(row)
    save(db)
    return row


MovementKind = Literal["expense", "income", "contribution", "refund", "transfer", "withdrawal", "refund_reversal", "transfer_reversal"]


class MovementPage(Strict):
    items: list[MovementRead]
    next_cursor: str | None


@router.get("/movements/page", response_model=MovementPage)
def movement_page(
    start: date | None = None, end: date | None = None,
    kind: MovementKind | None = None,
    account_id: int | None = Query(default=None, gt=0),
    category: str | None = Query(default=None, max_length=60),
    text: str | None = Query(default=None, max_length=120),
    min_cents: int | None = Query(default=None, ge=1, le=10_000_000_000),
    max_cents: int | None = Query(default=None, ge=1, le=10_000_000_000),
    cursor: str | None = Query(default=None, max_length=160),
    limit: int = Query(default=50, ge=1, le=100),
    user=Depends(current_user), db=Depends(get_db),
):
    if (start and end and start > end) or (min_cents and max_cents and min_cents > max_cents):
        raise HTTPException(422, "Intervalo inválido.")
    if account_id is not None and db.scalar(select(FinancialAccount.id).where(
        FinancialAccount.user_id == user.id, FinancialAccount.id == account_id,
    )) is None:
        raise HTTPException(404, "Conta não encontrada.")
    ledger = ledger_union(user.id)
    query = select(ledger)
    if start:
        query = query.where(ledger.c.on_date >= start)
    if end:
        query = query.where(ledger.c.on_date <= end)
    if kind:
        query = query.where(ledger.c.kind == kind)
    if account_id is not None:
        query = query.where(or_(ledger.c.account_id == account_id, ledger.c.destination_id == account_id))
    if category:
        query = query.where(ledger.c.category == category)
    if min_cents:
        query = query.where(ledger.c.amount_cents >= min_cents)
    if max_cents:
        query = query.where(ledger.c.amount_cents <= max_cents)
    if text and text.strip():
        needle = merchant_key(text)
        labels = [item["id"] for item in catalog() if needle in merchant_key(item["label"])]
        query = query.where(or_(ledger.c.description.icontains(text.strip(), autoescape=True),
                               ledger.c.category.in_(labels),
                               ledger.c.merchant_evidence == merchant_digest(user.id, needle)))
    scope = ("movements",user.id,start,end,kind,account_id,category,text,min_cents,max_cents)
    if cursor:
        try:
            raw_date, raw_kind, raw_id = decode(scope,cursor).split(":")
            last_date, last_id = date.fromisoformat(raw_date), int(raw_id)
            if raw_kind not in get_args(MovementKind) or not 0 < last_id < 2**63:
                raise ValueError()
        except (ValueError, OverflowError):
            raise HTTPException(422, "Cursor inválido.") from None
        query = query.where(or_(
            ledger.c.on_date < last_date,
            and_(ledger.c.on_date == last_date, ledger.c.kind > raw_kind),
            and_(ledger.c.on_date == last_date, ledger.c.kind == raw_kind, ledger.c.id < last_id),
        ))
    rows = db.execute(ordered_movements(query, ledger).limit(limit + 1)).mappings().all()
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = encode(scope, f"{last['on_date']}:{last['kind']}:{last['id']}")
    return {"items": enrich_movements(db, user.id, rows[:limit]), "next_cursor": next_cursor}


@router.get("/movements", response_model=list[MovementRead])
def movements(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
              user=Depends(current_user), db=Depends(get_db)):
    ledger = ledger_union(user.id)
    query = ordered_movements(select(ledger).where(ledger.c.kind != "withdrawal"), ledger).offset(offset).limit(limit)
    return enrich_movements(db, user.id, db.execute(query).mappings().all())


def ordered_movements(query, ledger):
    return query.order_by(ledger.c.on_date.desc(), ledger.c.kind, ledger.c.id.desc())


def ledger_union(uid):
    # União somente de leitura: não cria uma segunda despesa para o mesmo aporte.
    entries = select(Entry.id, Entry.request_id, Entry.kind, Entry.category,
        Entry.amount_cents, Entry.on_date, Entry.description, Entry.essential,
        Entry.payment_method, literal(None).label("goal_id"), Entry.account_id, Entry.essential_reviewed,
        literal(None).label("destination_id"), Entry.merchant_evidence).where(Entry.user_id == uid)
    contributions = select(Contribution.id, Contribution.request_id,
        literal("contribution"), literal("goal_contribution"), Contribution.amount_cents,
        Contribution.on_date, literal(""), literal(False), literal("transfer"),
        Contribution.goal_id, Contribution.account_id, literal(False), literal(None), literal(None)).join(Goal, Goal.id == Contribution.goal_id).where(
            Contribution.user_id == uid, Goal.user_id == uid)
    refunds = select(PurchaseRefund.id, PurchaseRefund.request_id, literal("refund"), Entry.category,
        PurchaseRefund.amount_cents, PurchaseRefund.on_date, literal("Estorno de compra"), literal(False),
        literal("other"), literal(None), Entry.account_id, literal(False), literal(None), Entry.merchant_evidence).join(Entry, Entry.id == PurchaseRefund.entry_id).where(
            PurchaseRefund.user_id == uid)
    transfers = select(AccountTransfer.id, AccountTransfer.request_id, literal("transfer"), literal("transfer"),
        AccountTransfer.amount_cents, AccountTransfer.on_date, literal("Transferência entre contas"), literal(False),
        literal("transfer"), literal(None), AccountTransfer.source_id, literal(False), AccountTransfer.destination_id, literal(None)).where(AccountTransfer.user_id == uid)
    withdrawals = select(GoalWithdrawal.id, GoalWithdrawal.request_id,
        literal("withdrawal"), literal("goal_withdrawal"), GoalWithdrawal.amount_cents,
        GoalWithdrawal.on_date, literal(""), literal(False), literal("transfer"),
        GoalWithdrawal.goal_id, GoalWithdrawal.account_id, literal(False), literal(None), literal(None)).where(GoalWithdrawal.user_id == uid)
    refund_cancels = select(Reversal.id, Reversal.request_id, literal("refund_reversal"), Entry.category,
        Reversal.amount_cents, Reversal.on_date, literal("Reversão de estorno"), literal(False), literal("other"),
        literal(None), Entry.account_id, literal(False), literal(None), Entry.merchant_evidence).select_from(Reversal).join(
        PurchaseRefund, PurchaseRefund.id == Reversal.refund_id).join(Entry, Entry.id == PurchaseRefund.entry_id).where(
        Reversal.user_id == uid, PurchaseRefund.user_id == uid, Entry.user_id == uid)
    transfer_cancels = select(Reversal.id, Reversal.request_id, literal("transfer_reversal"), literal("transfer"),
        Reversal.amount_cents, Reversal.on_date, literal("Reversão de transferência"), literal(False), literal("transfer"),
        literal(None), AccountTransfer.destination_id, literal(False), AccountTransfer.source_id, literal(None)).join(
        AccountTransfer, AccountTransfer.id == Reversal.transfer_id).where(Reversal.user_id == uid, AccountTransfer.user_id == uid)
    return union_all(entries, contributions, refunds, transfers, withdrawals, refund_cancels, transfer_cancels).subquery()


def enrich_movements(db, uid, mappings):
    rows = [{key: value for key, value in row.items() if key not in {"destination_id", "merchant_evidence"}}
            for row in mappings]
    goal_ids = [r["goal_id"] for r in rows if r["goal_id"]]
    titles = {g.id: g.title for g in db.scalars(select(Goal).where(Goal.user_id == uid, Goal.id.in_(goal_ids)))}
    entry_ids = [r["id"] for r in rows if r["kind"] in {"expense", "income"}]
    contexts = {e.id: e.context for e in db.scalars(select(Entry).where(Entry.user_id == uid, Entry.id.in_(entry_ids)))}
    for r in rows:
        r["context"] = contexts.get(r["id"], {}) if r["kind"] in {"expense", "income"} else {}
        if r["goal_id"]:
            r["description"] = titles.get(r["goal_id"], "")
    return rows


@router.get("/entries/page")
def entry_page(start: date | None = None, end: date | None = None,
               cursor: str | None = Query(None,max_length=160), limit: int = Query(50,ge=1,le=100),
               user=Depends(current_user), db=Depends(get_db)):
    if start and end and start>end:
        raise HTTPException(422,"Intervalo inválido")
    q=select(Entry).where(Entry.user_id==user.id)
    if start:
        q=q.where(Entry.on_date>=start)
    if end:
        q=q.where(Entry.on_date<=end)
    return page(db,Entry,("entries",user.id,start,end),q,Entry.on_date,limit,cursor,EntryRead.model_validate)


@router.get("/goals/{item_id}/contributions/page")
def contribution_page(item_id:int,cursor:str|None=Query(None,max_length=160),limit:int=Query(50,ge=1,le=100),
                      user=Depends(current_user),db=Depends(get_db)):
    owned(db,Goal,item_id,user.id)
    q=select(Contribution).where(Contribution.user_id==user.id,Contribution.goal_id==item_id)
    return page(db,Contribution,("contributions",user.id,item_id),q,Contribution.on_date,limit,cursor,ContributionRead.model_validate)


@router.get("/goals/page")
def goal_page(cursor:str|None=Query(None,max_length=160),limit:int=Query(100,ge=1,le=100),
              user=Depends(current_user),db=Depends(get_db)):
    scope=("goals",user.id)
    after=int(decode(scope,cursor)) if cursor else 0
    rows=db.scalars(select(Goal).where(Goal.user_id==user.id,Goal.id>after).order_by(Goal.id).limit(limit+1)).all()
    token=encode(scope,str(rows[limit-1].id)) if len(rows)>limit else None
    return {"items":with_totals(db,user.id,rows[:limit]),"next_cursor":token}
