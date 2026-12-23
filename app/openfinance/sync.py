"""Provider to diary. Idempotent, one lease per item, wallet lock for every write."""

import logging
import time
from datetime import UTC, date, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.balance import lock_wallet
from app.categories import EXPENSE_CATEGORIES, INCOME_CATEGORIES
from app.classification import learned_categories, suggest
from app.crypto import seal
from app.db import SessionLocal
from app.ingestion import make_entry
from app.models import (
    AccountTransfer,
    Entry,
    FinancialAccount,
    PluggyAccount,
    PluggyEvent,
    PluggyItem,
    PluggyRevocation,
    PluggyTransaction,
    PurchaseRefund,
    User,
)
from app.openfinance.client import PluggyError, client
from app.openfinance.mapping import loan_summary, signed_cents, translate
from app.schemas import today

logger = logging.getLogger("expenses_diary.openfinance")
LEASE, WINDOW, BATCH = 300, 60, 300
READY = {"UPDATED", "OUTDATED"}


def new_account(db, uid, name, opening_cents, opening_date):
    key = str(uuid4())
    row = FinancialAccount(user_id=uid, request_id=key, protected_label=seal(name[:80], uid, "account", key),
                           opening_cents=opening_cents, opening_date=opening_date)
    db.add(row)
    db.flush()
    return row


def claim(item_id):
    now = int(time.time())
    with SessionLocal() as db:
        changed = db.execute(update(PluggyItem).where(
            PluggyItem.id == item_id, PluggyItem.lease_until <= now).values(lease_until=now + LEASE))
        db.commit()
        return bool(changed.rowcount)


def finish(item_id, started, error=None):
    with SessionLocal() as db:
        row = db.get(PluggyItem, item_id, with_for_update=True)
        if row is None:
            return
        row.lease_until = 0
        if error is None:
            row.failures, row.synced_at = 0, started
            if row.requested_at <= started:
                row.requested_at = 0
        else:
            row.failures += 1
            # Exponential wait. A new request from the user or a webhook starts again.
            wait = min(6 * 3600, 60 * 2 ** min(row.failures, 9))
            row.requested_at = int(time.time()) + wait if error.retryable and row.failures < 10 else 0
        db.commit()


def sync_item(item_id):
    """Returns a short code for the caller. Never raises provider errors."""
    if not claim(item_id):
        return "busy"
    started, error = int(time.time()), None
    try:
        return run(item_id)
    except PluggyError as exc:
        error = exc
        if exc.code == "not_found":
            set_status(item_id, "DELETED")
        return exc.code
    except (HTTPException, SQLAlchemyError) as exc:
        logger.warning("Open Finance sync failed type=%s", type(exc).__name__)
        error = PluggyError("storage")
        return "storage"
    finally:
        finish(item_id, started, error)


def set_status(item_id, status, **data):
    with SessionLocal() as db:
        row = db.get(PluggyItem, item_id, with_for_update=True)
        if row is not None:
            row.status = status[:24]
            if data:
                row.data = {**row.data, **data}
            db.commit()


def run(item_id):
    with SessionLocal() as db:
        item = db.get(PluggyItem, item_id)
        if item is None:
            return "missing"
        uid, first = item.user_id, item.synced_at == 0
        owner = db.scalar(select(User.name).where(User.id == uid)) or ""
        events = db.scalars(select(PluggyEvent).where(
            PluggyEvent.item_id == item_id, PluggyEvent.done.is_(False)).limit(200)).all()
        event_ids = [e.id for e in events]
        removed = {i for e in events if e.kind == "transactions/deleted" for i in e.ids}
        changed = sorted({i for e in events if e.kind == "transactions/updated" for i in e.ids} - removed)
    remote = client.item(item_id)
    bank = str((remote.get("connector") or {}).get("name") or "Banco")[:60]
    set_status(item_id, str(remote.get("status") or "UPDATING"), bank=bank,
               execution=str(remote.get("executionStatus") or "")[:40],
               consent_expires_at=remote.get("consentExpiresAt"))
    if remote.get("status") not in READY:
        return "waiting"
    accounts = [a for a in client.accounts(item_id) if a.get("type") in {"BANK", "CREDIT"}]
    accounts.sort(key=lambda a: a["type"])  # Bank first: it originates card payments.
    blocked = False
    for account in accounts:
        if account.get("currencyCode", "BRL") != "BRL":
            continue
        raws = {}
        # Without a webhook the recent window still catches changes and confirmations.
        filters = {} if first else {"dateFrom": (today() - timedelta(days=WINDOW)).isoformat()}
        for raw in client.transactions(account["id"], **filters):
            raws[raw.get("id")] = raw
        if not first:
            since = (datetime.now(UTC) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            for raw in client.transactions(account["id"], createdAtFrom=since):
                raws[raw.get("id")] = raw
        if changed:
            for raw in client.by_ids(account["id"], changed):
                raws[raw.get("id")] = raw
        movements = {key: value for key, raw in raws.items() if key and key not in removed
                     and (value := translate(raw, account, today(), owner))}
        blocked |= not store_account(uid, item_id, account, bank, movements)
    for identifier in removed:
        remove(uid, identifier)
    try:
        loans = [value for raw in client.loans(item_id) if (value := loan_summary(raw))]
    except PluggyError as exc:
        if exc.retryable:
            raise
        loans = None  # The plan or the bank may not offer this product.
    with SessionLocal() as db:
        row = db.get(PluggyItem, item_id, with_for_update=True)
        if row is not None and loans is not None:
            row.data = {**row.data, "loans": loans[:30]}
        if event_ids and not blocked:
            db.execute(update(PluggyEvent).where(PluggyEvent.id.in_(event_ids)).values(done=True))
        db.commit()
    return "needs_account" if blocked else "ok"


def store_account(uid, item_id, account, bank, movements):
    """Creates the diary account when there is no doubt. Otherwise the owner chooses."""
    balance = signed_cents(account.get("balance"))
    if account["type"] == "CREDIT":
        balance = -balance  # The provider reports how much is owed.
    with SessionLocal() as db:
        lock_wallet(db, uid)
        if db.get(PluggyItem, item_id) is None:
            return True
        row = db.get(PluggyAccount, account["id"])
        if row is None:
            row = PluggyAccount(id=account["id"], item_id=item_id, user_id=uid, type=account["type"])
            db.add(row)
        elif row.user_id != uid:
            raise PluggyError("ownership", retryable=False)
        row.balance_cents = balance
        fresh = row.account_id is None
        if fresh and not row.created:
            linked = select(PluggyAccount.account_id).where(PluggyAccount.user_id == uid, PluggyAccount.account_id.is_not(None))
            savings = select(PluggyAccount.savings_id).where(PluggyAccount.user_id == uid, PluggyAccount.savings_id.is_not(None))
            if db.scalar(select(func.count()).select_from(FinancialAccount).where(
                    FinancialAccount.user_id == uid, FinancialAccount.archived.is_(False),
                    FinancialAccount.id.not_in(linked), FinancialAccount.id.not_in(savings))):
                db.commit()
                return False
            row.created = True
        if fresh:
            effective = [m for m in movements.values() if not m["pending"] and m["special"] != "sweep"]
            net = sum(m["amount_cents"] * (1 if m["kind"] == "income" else -1) for m in effective)
            opening = min([date.fromisoformat(m["on_date"]) for m in effective], default=today())
            name = f"{bank} · {'Cartão' if account['type'] == 'CREDIT' else 'Conta'}"
            row.account_id = new_account(db, uid, name, balance - net, opening).id
        db.commit()
    ordered = sorted(movements.items(), key=lambda pair: (pair[1]["on_date"], pair[0]))
    for start in range(0, len(ordered), BATCH):
        with SessionLocal() as db:
            lock_wallet(db, uid)
            row = db.get(PluggyAccount, account["id"])
            if row is None:
                return True
            batch = ordered[start:start + BATCH]
            learned = learned_categories(db, uid, [
                {"context": {"merchant": m["merchant"]}} for _, m in batch if m["merchant"]])
            for key, movement in batch:
                apply(db, uid, row, key, movement, bank, learned)
                db.flush()
            db.commit()
    return True


def apply(db, uid, account, key, movement, bank, learned):
    row = db.get(PluggyTransaction, key)
    if row is not None and row.user_id != uid:
        raise PluggyError("ownership", retryable=False)
    if row is None:
        row = PluggyTransaction(id=key, user_id=uid, pluggy_account_id=account.id, status="pending")
        row.data = movement
        db.add(row)
    elif row.status != "pending":
        refresh(db, uid, row, movement)
        return
    row.data = movement
    if movement["pending"]:
        return
    book(db, uid, account, row, movement, bank, learned)


def refresh(db, uid, row, movement):
    """Amount and date belong to the bank. Category and notes belong to the owner."""
    old = row.data
    if all(old.get(k) == movement[k] for k in ("on_date", "amount_cents", "kind")):
        return
    row.data = {**old, **{k: movement[k] for k in ("on_date", "amount_cents", "kind")}}
    day = date.fromisoformat(movement["on_date"])
    if row.entry_id and (entry := db.get(Entry, row.entry_id)) is not None:
        if entry.kind != movement["kind"] or db.scalar(select(PurchaseRefund.id).where(PurchaseRefund.entry_id == entry.id).limit(1)):
            row.status = "review"
            row.data = {**row.data, "reason": "changed"}
            return
        context = dict(entry.context)
        entry.amount_cents, entry.on_date = movement["amount_cents"], day
        if context.get("occurred_at") and context["occurred_at"][:10] != movement["on_date"]:
            context.pop("occurred_at")
        entry.context = {**context, "weekday": day.weekday()}
    elif row.transfer_id and (transfer := db.get(AccountTransfer, row.transfer_id)) is not None:
        transfer.amount_cents, transfer.on_date = movement["amount_cents"], day


def transfer_between(db, uid, row, source, destination, movement, key="main"):
    transfer = AccountTransfer(
        user_id=uid, request_id=str(uuid5(NAMESPACE_URL, f"pluggy-transfer:{uid}:{row.id}:{key}")),
        source_id=source, destination_id=destination, amount_cents=movement["amount_cents"],
        on_date=date.fromisoformat(movement["on_date"]))
    db.add(transfer)
    db.flush()
    row.transfer_id, row.status = transfer.id, "booked"
    return transfer


def counterpart(db, uid, row, movement, special, days, statuses):
    """The other side of the same operation, already read from another connected account."""
    day = date.fromisoformat(movement["on_date"])
    for other in db.scalars(select(PluggyTransaction).where(
            PluggyTransaction.user_id == uid, PluggyTransaction.pluggy_account_id != row.pluggy_account_id,
            PluggyTransaction.entry_id.is_(None), PluggyTransaction.status.in_(statuses)).order_by(PluggyTransaction.id)):
        data = other.data
        if (data.get("special") == special and data["amount_cents"] == movement["amount_cents"]
                and data["kind"] != movement["kind"] and not data.get("paired")
                and abs((date.fromisoformat(data["on_date"]) - day).days) <= days):
            return other
    return None


def ask(row, reason, **extra):
    row.status = "review"
    row.data = {**row.data, "reason": reason, **extra}


def pair(row, other):
    row.data, other.data = {**row.data, "paired": other.id}, {**other.data, "paired": row.id}


def book(db, uid, account, row, movement, bank, learned, *, decided=False):
    special, spending = movement["special"], movement["kind"] == "expense"
    if special == "sweep":
        row.status = "ignored"
        return
    if special == "savings" and not decided:
        if account.savings_id is None:
            opening = db.get(FinancialAccount, account.account_id).opening_date
            account.savings_id = new_account(db, uid, f"{bank} · Guardado e investido", 0, opening).id
        ends = (account.account_id, account.savings_id)
        transfer_between(db, uid, row, *(ends if spending else ends[::-1]), movement)
        return
    if special in {"card_payment", "own_transfer"} and not decided:
        other = counterpart(db, uid, row, movement, special, 5 if special == "card_payment" else 1, ("booked", "review"))
        if other is not None:
            there = db.get(PluggyAccount, other.pluggy_account_id).account_id
            source, destination = (account.account_id, there) if spending else (there, account.account_id)
            if other.transfer_id and (transfer := db.get(AccountTransfer, other.transfer_id)) is not None:
                transfer.source_id, transfer.destination_id = source, destination
                row.transfer_id, row.status = transfer.id, "booked"
            else:
                transfer = transfer_between(db, uid, row, source, destination, movement)
                other.transfer_id, other.status = transfer.id, "booked"
            pair(row, other)
            return
        if special == "card_payment" and account.type == "CREDIT":
            # The bank side may arrive later and will complete this transfer.
            transfer_between(db, uid, row, None, account.account_id, movement)
            return
        ask(row, special)
        return
    if not decided and (found := duplicate_of(db, uid, account, movement)):
        entry, certain = found
        if certain:
            row.entry_id, row.status = entry.id, "booked"
        else:
            ask(row, "duplicate", candidate=entry.id)
        return
    context = {"merchant": movement["merchant"] or None, "occurred_at": movement["clock"]}
    choice = suggest({"kind": movement["kind"], "context": context}, learned)
    allowed = EXPENSE_CATEGORIES if spending else INCOME_CATEGORIES
    if choice["classification_source"] == "unclassified" and movement["hint"] in allowed:
        choice = {"category": movement["hint"], "classification_source": "provider"}
    try:
        entry = make_entry(
            user_id=uid, source="pluggy", request_id=str(uuid5(NAMESPACE_URL, f"pluggy:{uid}:{row.id}")),
            account_id=account.account_id, kind=movement["kind"], category=choice["category"],
            amount_cents=movement["amount_cents"], on_date=date.fromisoformat(movement["on_date"]), description="",
            essential=False, payment_method="credit" if account.type == "CREDIT" else "other", context=context)
    except ValueError:  # An unusual shop name must not lose the movement.
        entry = make_entry(
            user_id=uid, source="pluggy", request_id=str(uuid5(NAMESPACE_URL, f"pluggy:{uid}:{row.id}")),
            account_id=account.account_id, kind=movement["kind"], category=choice["category"],
            amount_cents=movement["amount_cents"], on_date=date.fromisoformat(movement["on_date"]), description="",
            essential=False, payment_method="other", context={})
    entry.context = {**entry.context, "classification_reviewed": False}
    db.add(entry)
    db.flush()
    row.entry_id, row.status = entry.id, "booked"


def duplicate_of(db, uid, account, movement):
    """Same direction and amount, close date, not linked to another bank movement."""
    day = date.fromisoformat(movement["on_date"])
    linked = select(PluggyTransaction.entry_id).where(
        PluggyTransaction.user_id == uid, PluggyTransaction.entry_id.is_not(None))
    candidates = db.scalars(select(Entry).where(
        Entry.user_id == uid, Entry.kind == movement["kind"], Entry.amount_cents == movement["amount_cents"],
        Entry.on_date.between(day - timedelta(days=2), day + timedelta(days=2)), Entry.id.not_in(linked),
        or_(Entry.account_id == account.account_id, Entry.account_id.is_(None), ~select(PluggyAccount.id).where(
            PluggyAccount.account_id == Entry.account_id, PluggyAccount.id != account.id).exists()),
    ).order_by(Entry.id)).all()
    if not candidates:
        return None
    exact = [e for e in candidates if e.on_date == day and e.account_id == account.account_id
             and e.context.get("source") in {"statement", "pluggy"}]
    if exact:
        return exact[0], True
    return min(candidates, key=lambda e: abs((e.on_date - day).days)), False


def remove(uid, identifier):
    with SessionLocal() as db:
        lock_wallet(db, uid)
        row = db.get(PluggyTransaction, identifier)
        if row is None or row.user_id != uid:
            return
        entry = db.get(Entry, row.entry_id) if row.entry_id else None
        if entry is not None and (entry.context.get("source") != "pluggy" or db.scalar(
                select(PurchaseRefund.id).where(PurchaseRefund.entry_id == entry.id).limit(1))):
            ask(row, "removed")
        elif row.transfer_id:
            ask(row, "removed")
        else:
            db.delete(row)
            db.flush()
            if entry is not None:
                db.delete(entry)
        db.commit()


ACTIONS = {
    "duplicate": {"same", "separate"}, "own_transfer": {"transfer", "regular"},
    "card_payment": {"regular", "ignore"}, "changed": {"accept"}, "removed": {"keep", "delete"},
}


def resolve(db, uid, row, action):
    """Called under the wallet lock with a review that belongs to the owner."""
    data = row.data
    if action not in ACTIONS.get(data.get("reason", ""), set()):
        raise HTTPException(422, "Resposta incompatível com esta dúvida.")
    account = db.get(PluggyAccount, row.pluggy_account_id)
    if action == "same":
        entry = db.scalar(select(Entry).where(Entry.id == data.get("candidate"), Entry.user_id == uid))
        taken = entry is not None and db.scalar(select(PluggyTransaction.id).where(PluggyTransaction.entry_id == entry.id).limit(1))
        if entry is None or taken:
            raise HTTPException(409, "O lançamento mudou. Escolha registrar separadamente.")
        row.entry_id, row.status = entry.id, "booked"
    elif action in {"separate", "regular"}:
        learned = learned_categories(db, uid, [{"context": {"merchant": data["merchant"]}}])
        book(db, uid, account, row, data, "", learned, decided=True)
        if action == "regular" and data["reason"] == "card_payment" and row.entry_id:
            db.get(Entry, row.entry_id).category = "dividas"
    elif action == "transfer":
        ends = (account.account_id, None)
        transfer_between(db, uid, row, *(ends if data["kind"] == "expense" else ends[::-1]), data)
    elif action == "ignore":
        row.status = "ignored"
    elif action == "keep" or action == "accept":
        row.status = "booked"
    else:
        entry = db.get(Entry, row.entry_id) if row.entry_id else None
        if entry is not None and db.scalar(select(PurchaseRefund.id).where(PurchaseRefund.entry_id == entry.id).limit(1)):
            raise HTTPException(409, "A compra possui estornos vinculados.")
        row.status, row.entry_id = "ignored", None
        db.flush()
        if entry is not None:
            db.delete(entry)


def revoke_pending():
    """Deletes consents at the provider. Retries until confirmed."""
    with SessionLocal() as db:
        ids = db.scalars(select(PluggyRevocation.item_id).order_by(PluggyRevocation.attempts).limit(50)).all()
    for item_id in ids:
        try:
            client.delete_item(item_id)
            done = True
        except PluggyError as exc:
            done = exc.code == "invalid_identifier"
        with SessionLocal() as db:
            if done:
                db.execute(delete(PluggyRevocation).where(PluggyRevocation.item_id == item_id))
            else:
                db.execute(update(PluggyRevocation).where(PluggyRevocation.item_id == item_id).values(
                    attempts=PluggyRevocation.attempts + 1))
            db.commit()
