"""Real loopback HTTP. Run against an isolated, migrated, empty MySQL and Redis."""

import asyncio, csv, random, time, sys
from datetime import timedelta
from uuid import uuid4
import httpx
from sqlalchemy import select, insert, func
from app.config import settings
from app.db import engine, SessionLocal
from app.models import User, Entry, LoginSession
from app.security import token_pair, digest
from app.schemas import today
from app.projection import rebuild


def seed():
    if (
        settings.environment != "test"
        or engine.url.host != "127.0.0.1"
        or not engine.url.database.endswith("_test")
    ):
        raise RuntimeError("Test DB only")
    users = []
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            raise RuntimeError("Use an empty DB")
        for index in range(100):
            user = User(name="load", email=f"{index}@example.invalid", password_hash="!")
            db.add(user)
            db.flush()
            device = str(uuid4())
            session = LoginSession(
                user_id=user.id,
                id=uuid4().hex * 2,
                device_hash=digest(device),
                refresh_hash=digest(str(uuid4())),
                expires_at=int(time.time()) + 4000,
            )
            db.add(session)
            users.append((session, device))
            db.execute(
                insert(Entry.__table__),
                [
                    dict(
                        user_id=user.id,
                        request_id=str(uuid4()),
                        kind="income",
                        category="salario",
                        amount_cents=100,
                        on_date=today() - timedelta(days=j % 365),
                        payment_method="pix",
                    )
                    for j in range(1000)
                ],
            )
            rebuild(db, user.id)
            db.commit()
    return users


async def main():
    users = seed()
    clients = [
        httpx.AsyncClient(
            base_url="http://127.0.0.1:8277",
            transport=httpx.AsyncHTTPTransport(local_address=f"127.0.0.{i + 2}"),
            timeout=15,
        )
        for i in range(100)
    ]
    writer = csv.writer(sys.stdout)
    writer.writerow(["phase", "sequence", "path", "status", "ms", "lag_ms", "pending"])
    pending = set()
    rng = random.Random(42)
    imports = {}

    async def request(phase, i, idx, op, due):
        client = clients[idx]
        session, device = users[idx]
        headers = {
            "X-Device-ID": device,
            "Authorization": "Bearer " + token_pair(session, "unused")["access_token"],
        }
        start = time.monotonic()
        try:
            if op == "write":
                r = await client.post(
                    "/entries",
                    headers=headers,
                    json=dict(
                        kind="expense",
                        amount_cents=10,
                        category="mercado",
                        on_date=str(today()),
                        request_id=str(uuid4()),
                    ),
                )
            elif op == "import":
                if idx in imports:
                    op = "confirm"
                    r = await client.post(
                        f"/imports/{imports.pop(idx)}/confirm",
                        headers=headers,
                        json={"selected": [0]},
                    )
                else:
                    op = "upload"
                    content = f"Data;Valor;Descrição\n01/11/2025;-{i + 1},56;Teste {i}\n".encode()
                    r = await client.post(
                        "/imports/preview?format=csv",
                        headers={**headers, "Content-Type": "text/csv"},
                        content=content,
                    )
                    if r.status_code == 200:
                        imports[idx] = r.json()["id"]
            else:
                r = await client.get("/" + op, headers=headers)
            status = r.status_code
        except httpx.HTTPError as exc:
            status = type(exc).__name__
        writer.writerow(
            [
                phase,
                i,
                op,
                status,
                round((time.monotonic() - start) * 1000, 2),
                round((start - due) * 1000, 2),
                len(pending),
            ]
        )

    i = 0
    for phase, duration, rate in [("normal", 900, 20), ("saturation", 300, 50), ("soak", 1800, 20)]:
        t = time.monotonic()
        for j in range(duration * rate):
            if j % 100 == 0:
                order = list(range(100))
                rng.shuffle(order)
                ops = (
                    ["movements/page"] * 30
                    + ["accounts"] * 30
                    + ["reports/weekly"] * 25
                    + ["write"] * 10
                    + ["import"] * 5
                )
                rng.shuffle(ops)
            due = t + j / rate
            await asyncio.sleep(max(0, due - time.monotonic()))
            task = asyncio.create_task(request(phase, i, order[j % 100], ops[j % 100], due))
            pending.add(task)
            task.add_done_callback(pending.discard)
            i += 1
    await asyncio.gather(*pending)
    for c in clients:
        await c.aclose()
    with SessionLocal() as db:
        for session, _ in users:
            rebuild(db, session.user_id, verify=True)
        print(
            "verified",
            len(users),
            "entries",
            db.scalar(select(func.count()).select_from(Entry)),
            file=sys.stderr,
        )


if __name__ == "__main__":
    asyncio.run(main())
