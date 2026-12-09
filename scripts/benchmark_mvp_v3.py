"""Synthetic ASGI/MySQL timings. Run with PYTHONPATH=. and a fresh migrated local _test DB."""
import json
import math
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert

from app.config import settings
from app.db import SessionLocal, engine
from app.main import app
from app.models import Entry, LoginSession, User
from app.schemas import today
from app.security import digest, token_pair
from app.statement_imports import parse_isolated


def stats(samples):
    data = sorted(samples)
    return {"n": len(data), "p50_ms": round(data[math.ceil(len(data) * .50) - 1], 2),
            "p95_ms": round(data[math.ceil(len(data) * .95) - 1], 2)}


def seed():
    now = int(time.time())
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            raise RuntimeError("Benchmark database must be empty.")
        users = [User(name="Fixture", email=f"bench-{i}@example.invalid", password_hash="unused")
                 for i in range(100)]
        db.add_all(users)
        db.flush()
        headers = []
        for user in users:
            device = str(uuid4())
            sid = LoginSession(id=uuid4().hex * 2, user_id=user.id, device_hash=digest(device),
                               expires_at=now + 3600, refresh_hash=digest(str(uuid4())))
            db.add(sid)
            bearer = token_pair(sid, "unused")["access_token"]
            headers.append({"X-Device-ID": device, "Authorization": f"Bearer {bearer}"})
        anchor = today()
        # One dense ledger and 99 light users. Use data-only rows like a controlled migration.
        for ix, user in enumerate(users):
            quantity = 10_000 if ix == 0 else 20
            for base in range(0, quantity, 500):
                rows = []
                for j in range(base, min(base + 500, quantity)):
                    rows.append({"request_id": str(uuid4()), "user_id": user.id, "kind": "expense",
                                 "category": "mercado", "amount_cents": 100 + j,
                                 "on_date": anchor - timedelta(days=j % 365),
                                 "description": "fixture supermarket", "essential": False,
                                 "essential_reviewed": False, "payment_method": "pix"})
                db.execute(insert(Entry).values(rows))
        db.commit()
        return headers


async def fixture_peer(app_scope, receive, send):
    """Simulate separate clients in-process without changing application trust settings."""
    if app_scope["type"] == "http":
        peer = next((value for name, value in app_scope["headers"] if name == b"x-bench-peer"), None)
        if peer is not None:
            app_scope = {**app_scope, "client": (peer.decode("ascii"), 9000)}
    await app(app_scope, receive, send)


def main():
    if (settings.environment != "test" or engine.dialect.name != "mysql"
            or engine.url.host != "127.0.0.1" or not (engine.url.database or "").endswith("_test")):
        raise RuntimeError("Use a disposable local MySQL _test database.")
    headers = seed()
    sizes = [10, 25, 50, 100]
    movement_path = os.getenv("MVP_BENCH_MOVEMENTS", "/movements")
    with TestClient(fixture_peer, raise_server_exceptions=False) as client:
        def operation(index):
            auth = {**headers[index], "X-Bench-Peer": f"198.51.100.{index + 1}"}
            out = []
            for group, path in (("ledger", movement_path), ("accounts", "/accounts"),
                                ("week", "/reports/weekly"), ("write", "/entries")):
                start = time.perf_counter()
                if group == "write":
                    row = client.post(path, headers=auth, json={
                        "request_id": str(uuid4()), "kind": "expense", "category": "mercado",
                        "amount_cents": 1000, "on_date": today().isoformat(),
                    })
                else:
                    row = client.get(path, headers=auth)
                out.append((group, (time.perf_counter() - start) * 1000, row.status_code))
            return out

        for size in sizes:
            latencies = defaultdict(list)
            codes = Counter()
            with ThreadPoolExecutor(max_workers=size) as pool:
                for batch in pool.map(operation, range(size)):
                    for group, elapsed, code in batch:
                        latencies[group].append(elapsed)
                        codes[code] += 1
            print(json.dumps({"virtual_users": size, "status": codes,
                              "latencies": {key: stats(value) for key, value in latencies.items()}}), flush=True)

        if movement_path.endswith("/page"):
            cursor = None
            times = []
            total = 0
            for _ in range(12):
                start = time.perf_counter()
                response = client.get(movement_path, headers=headers[0],
                                      params={"text": "supermarket", **({"cursor": cursor} if cursor else {})})
                response.raise_for_status()
                times.append((time.perf_counter() - start) * 1000)
                page = response.json()
                total += len(page["items"])
                cursor = page["next_cursor"]
            assert total == 600 and cursor
            print(json.dumps({"search_10k": stats(times), "rows_visited": total}), flush=True)

    payload = ("Data;Valor\n" + "01/01/2025;-12,34\n" * 1000).encode()
    samples = []
    for _ in range(15):
        start = time.perf_counter()
        rows = parse_isolated(payload, "csv")
        samples.append((time.perf_counter() - start) * 1000)
        assert len(rows) == 1000
    print(json.dumps({"csv_1000_worker": stats(samples)}), flush=True)


if __name__ == "__main__":
    main()
