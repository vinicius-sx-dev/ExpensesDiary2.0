"""Independent oracle: recompute daily totals by enumerating all accepted facts."""

from datetime import date, timedelta
from uuid import uuid4

from fastapi import HTTPException
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select

from app.balance import ensure_funded, lock_wallet, protect_funding_changes
from app.db import SessionLocal
from app.models import (
    AccountTransfer,
    Contribution,
    Entry,
    FinancialAccount,
    Goal,
    GoalWithdrawal,
    PurchaseRefund,
    Reversal,
    User,
)
from app.projection import days
from app.reserves import protect_reserve

origin = date(2025, 1, 1)
operations = st.lists(
    st.tuples(
        st.sampled_from(
            ("income", "expense", "fund", "withdraw", "refund", "cancel", "remove", "transfer")
        ),
        st.integers(0, 6),
        st.integers(1, 150),
    ),
    min_size=5,
    max_size=14,
)


def totals(events, day):
    cash = sum(value for when, value, _, _ in events if when <= day)
    reserve = sum(value for when, _, value, _ in events if when <= day)
    return cash - reserve, reserve


@given(operations)
@settings(max_examples=100, deadline=None, derandomize=True)
def test_replay(sequence):
    with SessionLocal() as db:
        owner = User(name="oracle", email=uuid4().hex + "@example.invalid", password_hash="!")
        db.add(owner)
        db.flush()
        uid = owner.id
        account = FinancialAccount(
            user_id=uid,
            request_id=str(uuid4()),
            opening_date=origin,
            opening_cents=100,
            protected_label=b"synthetic",
        )
        goal = Goal(user_id=uid, title="oracle")
        db.add_all([goal, account])
        db.flush()
        base = Entry(
            user_id=uid,
            request_id=str(uuid4()),
            kind="expense",
            category="mercado",
            amount_cents=50,
            on_date=origin,
            payment_method="pix",
        )
        db.add(base)
        db.commit()
        facts = [(0, 100, 0, "opening"), (0, -50, 0, "purchase")]
        removable = []
        refunds = []
        for op, d, value in sequence:
            day = origin + timedelta(days=d)
            props = dict(user_id=uid, on_date=day, amount_cents=value, request_id=str(uuid4()))
            lock_wallet(db, uid)
            accepted = True
            effect = None
            if op in ("income", "expense"):
                row = Entry(
                    **props,
                    kind=op,
                    category="mercado" if op == "expense" else "salario",
                    payment_method="pix",
                )
                effect = (d, value if op == "income" else -value, 0, op)
                removable.append((row, effect))
                db.add(row)
            elif op in ("fund", "withdraw"):
                funding = op == "fund"
                accepted = all(totals(facts, t)[0 if funding else 1] >= value for t in range(d, 7))
                try:
                    if funding:
                        ensure_funded(db, uid, day, value)
                    else:
                        protect_reserve(db, uid, goal.id, day, value)
                except HTTPException as exc:
                    assert exc.status_code == 409 and not accepted
                else:
                    assert accepted
                    db.add(
                        (Contribution if funding else GoalWithdrawal)(
                            **props, goal_id=goal.id, allocation="wallet"
                        )
                    )
                    effect = (d, 0, value if funding else -value, op)
            elif op == "remove" and removable:
                row, old = removable[-1]
                accepted = not any(
                    old[1] > 0 and t >= old[0] and kind == "fund" and totals(facts, t)[0] < old[1]
                    for t, _, _, kind in facts
                )
                try:
                    protect_funding_changes(db, uid, {row.on_date: -old[1]})
                except HTTPException as exc:
                    assert exc.status_code == 409 and not accepted
                else:
                    assert accepted
                    db.delete(row)
                    removable.pop()
                    facts.remove(old)
            elif op == "refund" and not refunds and not any(x[3] == "refund" for x in facts):
                amount = min(50, value)
                props["amount_cents"] = amount
                refund = PurchaseRefund(**props, entry_id=base.id)
                db.add(refund)
                refunds.append((d, refund))
                effect = (d, amount, 0, op)
            elif op == "cancel" and refunds and refunds[0][0] <= d:
                refund = refunds[0][1]
                amount = refund.amount_cents
                accepted = not any(
                    kind == "fund" and t >= d and totals(facts, t)[0] < amount
                    for t, _, _, kind in facts
                )
                try:
                    protect_funding_changes(db, uid, {day: -amount})
                except HTTPException as exc:
                    assert exc.status_code == 409 and not accepted
                else:
                    assert accepted
                    props["amount_cents"] = amount
                    db.add(Reversal(**props, refund_id=refund.id, reason=b"test", created_at=1))
                    refunds.clear()
                    effect = (d, -amount, 0, op)
            elif op == "transfer":
                db.add(AccountTransfer(**props, source_id=None, destination_id=account.id))
            if accepted:
                db.commit()
                if effect:
                    facts.append(effect)
            else:
                db.rollback()
            actual = {
                r.on_date: (r.available, r.reserved, r.funds)
                for r in db.execute(select(days).where(days.c.user_id == uid))
            }
            expected = {
                origin + timedelta(days=t): (
                    *totals(facts, t),
                    sum(day == t and tag == "fund" for day, _, _, tag in facts),
                )
                for t, _, _, _ in facts
            }
            assert actual == expected
            db.rollback()
