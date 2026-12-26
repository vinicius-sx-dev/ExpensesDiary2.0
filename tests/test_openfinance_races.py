"""Concurrency on real row locks."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select
from test_openfinance import balances, entries, provider, reference, sign, tx, user_id  # noqa: F401
from test_security_finance import login

from app.db import SessionLocal, engine
from app.models import Entry, PluggyItem, PluggyTransaction
from app.openfinance.sync import sync_item

pytestmark = pytest.mark.skipif(engine.dialect.name != "mysql", reason="Requires MySQL row locks")


def test_parallel_connections_webhooks_and_manual_writes(client, provider):  # noqa: F811
    headers, _ = login(client)
    item, bank = provider.bank(reference(user_id()), balance=0.0)
    provider.transactions[bank] = [tx(f"LOJA {i}", -(i + 1.0), days=i % 40) for i in range(60)]

    def webhook(n):
        body = json.dumps({"id": f"e{n % 3}", "event": "item/updated", "itemId": item}).encode()
        return client.post("/openfinance/webhook", content=body, headers=sign(body)).status_code

    def manual(n):
        return client.post("/entries", headers=headers, json={
            "request_id": f"00000000-0000-4000-8000-{n:012d}", "kind": "income", "category": "salario",
            "amount_cents": 777, "on_date": "2026-01-10"}).status_code

    assert client.post("/openfinance/items", headers=headers, json={"item_id": item}).status_code == 202
    with ThreadPoolExecutor(8) as threads:
        jobs = [threads.submit(sync_item, item) for _ in range(6)] + [threads.submit(webhook, n) for n in range(6)]
        jobs += [threads.submit(manual, n) for n in range(6)]
        results = [j.result() for j in jobs]
    assert not [r for r in results if r not in {"ok", "busy", 201, 202, 429}], results
    sync_item(item)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(PluggyTransaction)) == 60
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.kind == "expense")) == 60
        assert db.get(PluggyItem, item).lease_until == 0
    assert balances(client, headers)["Banco Teste · Conta"] == 0


def test_parallel_answers_register_once(client, provider):  # noqa: F811
    headers, _ = login(client)
    data = "Data;Valor\n01/11/2026;45,90\n02/11/2026;10,00\n".encode()
    preview = client.post("/imports/preview?format=csv", content=data, headers={**headers, "Content-Type": "text/csv"}).json()
    path = f"/imports/{preview['id']}"
    with ThreadPoolExecutor(6) as threads:
        codes = list(threads.map(lambda _: client.post(path + "/answers", headers=headers, json={
            "question_id": "invert", "action": "accept"}).status_code, range(6)))
        assert set(codes) == {200}
        list(threads.map(lambda _: client.post(path + "/confirm", headers=headers, json={"selected": [0, 1]}).status_code, range(6)))
    assert [e["kind"] for e in entries(client, headers)] == ["expense", "expense"]
