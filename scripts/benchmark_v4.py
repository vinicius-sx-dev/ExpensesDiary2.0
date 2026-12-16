"""Run with PYTHONPATH=. on a disposable migrated MySQL database."""

import json, time, statistics
from datetime import date, timedelta
from sqlalchemy import event, insert, inspect
from app.db import engine, SessionLocal
from app.models import User, Entry, Goal, Contribution, Budget
from app.balance import lock_wallet, ensure_funded, protect_funding_changes
from app.reports import build_report

assert engine.url.host == "127.0.0.1" and engine.url.database.endswith("_test")
projected = inspect(engine).has_table("wallet_days")
calls = []


@event.listens_for(engine, "before_cursor_execute")
def count(conn, cursor, sql, params, context, many):
    calls.append(sql)


start = date(2025, 12, 29)
end = start + timedelta(days=6)
for size, budgets, goals in [(1000, 1, 1), (10000, 20, 30), (100000, 60, 100)]:
    with SessionLocal() as db:
        u = User(name="bench", email=f"{size}@example.invalid", password_hash="!")
        db.add(u)
        db.flush()
        uid = u.id
        rows = [
            Goal(user_id=uid, title="test", deadline=end, target_cents=5000) for _ in range(goals)
        ]
        db.add_all(rows)
        db.flush()
        for i in range(budgets):
            db.add(
                Budget(
                    user_id=uid,
                    month=date(2026, 1, 1) if i % 2 else date(2025, 12, 1),
                    category="total" if i < 2 else str(i),
                    limit_cents=500,
                )
            )
        db.flush()
        for base in range(0, size, 1000):
            db.execute(
                insert(Entry.__table__),
                [
                    dict(
                        user_id=uid,
                        request_id=str(i),
                        kind="income",
                        category="salary",
                        amount_cents=100,
                        on_date=end - timedelta(days=i % 365),
                        payment_method="cash",
                    )
                    for i in range(base, base + 1000)
                ],
            )
        db.execute(
            insert(Contribution.__table__),
            [
                dict(
                    user_id=uid,
                    goal_id=rows[0].id,
                    request_id=str(i),
                    on_date=end - timedelta(days=i),
                    amount_cents=5,
                )
                for i in range(30)
            ],
        )
        if projected:
            from app.projection import rebuild

            rebuild(db, uid)
        db.commit()
        for name, fn in [
            ("fund", lambda: ensure_funded(db, uid, end, 50)),
            ("correct", lambda: protect_funding_changes(db, uid, {end - timedelta(days=40): -50})),
            ("report", lambda: build_report(db, uid, start)),
        ]:
            for trial in range(3):
                samples = []
                for i in range(11):
                    calls.clear()
                    t = time.perf_counter()
                    lock_wallet(db, uid)
                    result = fn()
                    db.rollback()
                    if i:
                        samples.append(round(1000 * (time.perf_counter() - t), 4))
                    if name == "report":
                        assert (
                            result["available_cents"] == size * 100 - 150
                            and len(result["budgets"]) == budgets
                        )
                print(
                    json.dumps(dict(size=size, name=name, trial=trial, sql=len(calls), ms=samples))
                )
