"""Simulated provider that follows the official SDK types (pluggy-sdk 0.98.0)."""
import hashlib
import hmac
import json
import time
from datetime import timedelta
from urllib.parse import parse_qs, urlencode
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
import pytest
from sqlalchemy import func, select
from test_security_finance import login

from app.config import settings
from app.db import SessionLocal
from app.models import AccountTransfer, Entry, PluggyItem, PluggyRevocation, PluggyTransaction, User
from app.openfinance import client as module
from app.openfinance.mapping import loan_summary, translate
from app.openfinance.routes import reference
from app.openfinance.sync import sync_item
from app.openfinance.worker import run_once
from app.schemas import today
from app.statement_generic import core  # noqa: F401  (same process as the readers)

SECRET = "whsec_teste"


def uid(name):
    return str(uuid5(NAMESPACE_URL, name))


def tx(name, amount, days=3, kind="DEBIT", status="POSTED", **extra):
    return {"id": uid(name), "date": f"{today() - timedelta(days=days)}T15:00:00.000Z", "description": name, "descriptionRaw": None,
            "amount": amount, "type": kind, "status": status, "currencyCode": "BRL", "category": None,
            "novoCampoDoProvedor": {"x": 1}, **extra}


class Provider:
    """Answers HTTP exactly at the boundary used by the client."""

    def __init__(self):
        self.items, self.accounts, self.transactions, self.loans = {}, {}, {}, {}
        self.calls, self.fail, self.key = [], {}, "key-1"

    def bank(self, owner, name="conta", kind="BANK", balance=1000.0, item="item"):
        item_id, account_id = uid(item), uid(name)
        self.items.setdefault(item_id, {"id": item_id, "status": "UPDATED", "executionStatus": "SUCCESS",
                                        "clientUserId": owner, "connector": {"name": "Banco Teste"}, "consentExpiresAt": None})
        self.accounts.setdefault(item_id, []).append({
            "id": account_id, "itemId": item_id, "type": kind, "balance": balance, "currencyCode": "BRL",
            "taxNumber": "111.222.333-44", "owner": "Pessoa Teste", "number": "0001/12345-6"})
        self.transactions.setdefault(account_id, [])
        return item_id, account_id

    def send(self, method, path, *, params=None, body=None, key=""):
        self.calls.append((method, path, dict(params or {})))

        def reply(status, value=None):
            return httpx.Response(status, content=b"" if value is None else json.dumps(value).encode())

        if path in self.fail:
            failure = self.fail[path]
            if isinstance(failure, Exception):
                raise failure
            return reply(failure, {})
        if path == "/auth":
            return reply(200, {"apiKey": self.key}) if body == {"clientId": "id", "clientSecret": "secret"} else reply(401, {})
        if key != self.key:
            return reply(403, {})
        if path == "/connect_token":
            self.token_body = body
            return reply(200, {"accessToken": "connect-token"})
        if path.startswith("/items/"):
            item = self.items.get(path[7:])
            if item is None:
                return reply(404, {})
            if method == "DELETE":
                del self.items[path[7:]]
                return reply(200, {"count": 1})
            return reply(200, item)
        if path in {"/accounts", "/loans"}:
            rows = (self.accounts if path == "/accounts" else self.loans).get(params["itemId"], [])
            return reply(200, {"results": rows, "page": 1, "totalPages": 1, "total": len(rows)})
        if path == "/v2/transactions":
            rows = self.transactions[params["accountId"]]
            if "ids" in params:
                rows = [r for r in rows if r["id"] in params["ids"].split(",")]
            if "dateFrom" in params:
                rows = [r for r in rows if r["date"][:10] >= params["dateFrom"]]
            start = int(params.get("after") or 0)
            following = f"https://evil.example/v2/transactions?{urlencode({'after': start + 2})}" if start + 2 < len(rows) else None
            return reply(200, {"results": rows[start:start + 2], "next": following})
        return reply(404, {})


@pytest.fixture
def provider(monkeypatch):
    fake = Provider()
    monkeypatch.setattr(settings, "pluggy_client_id", "id")
    monkeypatch.setattr(settings, "pluggy_client_secret", "secret")
    monkeypatch.setattr(settings, "pluggy_webhook_secret", SECRET)
    monkeypatch.setattr(module.client, "_send", fake.send)
    monkeypatch.setattr(module.client, "_expires", 0.0)
    return fake


def user_id(email="alice@example.com"):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email)) or db.scalar(select(func.min(User.id)))


def connect(client, headers, provider, item):
    response = client.post("/openfinance/items", headers=headers, json={"item_id": item})
    assert response.status_code == 202, response.text


def entries(client, headers):
    return client.get("/entries?limit=100", headers=headers).json()


def balances(client, headers):
    return {a["label"]: a["available_cents"] for a in client.get("/accounts", headers=headers).json()}


def test_disabled_until_the_keys_exist(client):
    headers, _ = login(client)
    assert client.get("/openfinance/status", headers=headers).json()["enabled"] is False
    refused = client.post("/openfinance/connect-token", headers=headers, json={"accepted": True})
    assert refused.status_code == 503 and refused.headers["X-Error-Code"] == "openfinance_disabled"
    assert client.get("/openfinance/items", headers=headers).json() == []
    assert client.post("/openfinance/webhook", content=b"{}").status_code == 503


def test_first_sync_books_history_and_matches_the_bank_balance(client, provider):
    headers, _ = login(client)
    token = client.post("/openfinance/connect-token", headers=headers, json={"accepted": True}).json()
    owner = reference(user_id())
    assert token["token"] == "connect-token" and provider.token_body["options"]["clientUserId"] == owner
    assert client.post("/openfinance/connect-token", headers=headers, json={"accepted": False}).status_code == 422
    item, account = provider.bank(owner, balance=1234.56)
    provider.transactions[account] = [
        tx("IFOOD *LOJA", -45.9), tx("SALARIO EMPRESA", 3000.1, kind="CREDIT", category="Salary"),
        tx("COMPRA CARTAO DEBITO MERCADO SOL", -10), tx("Pix enviado Joana Exemplo da Silva", -30),
        tx("AGENDADO", -99, status="PENDING"), tx("COMPRA FUTURA", -99, days=-5), tx("US", -5, currencyCode="USD"),
        tx("TAXA DESCONHECIDA", -1.005, category="Internet")]
    connect(client, headers, provider, item)
    found = {(e["category"], e["amount_cents"], e["context"].get("merchant")) for e in entries(client, headers)}
    assert found == {("delivery", 4590, "iFood"), ("salario", 300010, None), ("mercado", 1000, "MERCADO SOL"),
                     ("outros", 3000, None), ("internet", 101, None)}
    assert balances(client, headers)["Banco Teste · Conta"] == 123456
    state = client.get("/openfinance/items", headers=headers).json()[0]
    assert state["state"] == "ok" and state["reviews"] == 0
    before = entries(client, headers)
    for _ in range(3):
        assert sync_item(item) == "ok"
    assert entries(client, headers) == before
    assert all(call[1] != "evil.example" for call in provider.calls)
    with SessionLocal() as db:
        blob = b"".join(db.scalars(select(PluggyTransaction.protected_data)).all()) + db.scalar(select(PluggyItem.protected_data))
        assert b"Joana" not in blob and "Joana" not in str([t.data for t in db.scalars(select(PluggyTransaction))])


def test_card_purchases_and_bill_never_count_twice(client, provider):
    headers, _ = login(client)
    owner = reference(user_id())
    item, bank = provider.bank(owner, "conta", balance=500.0)
    _, card = provider.bank(owner, "cartao", "CREDIT", balance=80.0)
    provider.transactions[bank] = [tx("PAGTO FATURA CARTAO", -200.0, days=10)]
    provider.transactions[card] = [
        tx("NETFLIX.COM", 55.9, status="PENDING"), tx("STEAM GAMES", 24.1, status="PENDING"),
        tx("PARCELA FUTURA", 70, days=-20, status="PENDING"),
        tx("Pagamento recebido", -200.0, days=9, kind="CREDIT")]
    connect(client, headers, provider, item)
    assert {(e["category"], e["payment_method"]) for e in entries(client, headers)} == {("streaming", "credit"), ("jogos", "credit")}
    assert balances(client, headers)["Banco Teste · Conta"] == 50000
    assert balances(client, headers)["Banco Teste · Cartão"] == -8000
    with SessionLocal() as db:
        transfer = db.scalars(select(AccountTransfer)).all()
        assert len(transfer) == 1 and transfer[0].source_id and transfer[0].destination_id
    # Confirmed on the bill later: same id, same entry.
    provider.transactions[card][0]["status"] = "POSTED"
    provider.transactions[card][0]["amount"] = 59.9
    provider.accounts[item][1]["balance"] = 84.0
    sync_item(item)
    assert sorted(e["amount_cents"] for e in entries(client, headers)) == [2410, 5990]
    assert balances(client, headers)["Banco Teste · Cartão"] == -8400


def test_savings_and_own_transfers_are_not_spending(client, provider):
    headers, _ = login(client)
    owner = reference(user_id())
    item, first = provider.bank(owner, "conta-a", balance=100.0)
    other, second = provider.bank(owner, "conta-b", balance=50.0, item="item-b")
    same = {"documentNumber": {"type": "CPF", "value": "11122233344"}}
    provider.transactions[first] = [
        tx("Aplicação CDB", -500.0), tx("Resgate CDB", 100.0, kind="CREDIT"), tx("BB Rende Fácil", -7.0),
        tx("Pix enviado", -40.0, paymentData={"receiver": same}), tx("Pix para outro banco", -60.0, paymentData={"receiver": same})]
    provider.transactions[second] = [tx("Pix recebido", 40.0, kind="CREDIT", paymentData={"payer": same})]
    connect(client, headers, provider, item)
    connect(client, headers, provider, other)
    review = client.get("/openfinance/reviews", headers=headers).json()
    # The second connection needs a decision: a diary account already exists only if created by the owner.
    assert [r["amount_cents"] for r in review] == [6000] and review[0]["actions"] == ["regular", "transfer"]
    assert entries(client, headers) == []
    assert client.post(f"/openfinance/reviews/{review[0]['id']}", headers=headers, json={"action": "same"}).status_code == 422
    assert client.post(f"/openfinance/reviews/{review[0]['id']}", headers=headers, json={"action": "transfer"}).status_code == 204
    values = balances(client, headers)
    assert values["Banco Teste · Guardado e investido"] == 40000
    assert sorted(v for k, v in values.items() if k == "Banco Teste · Conta") in ([5000], [10000])


def test_duplicates_from_manual_and_statement_entries(client, provider):
    headers, _ = login(client)
    account = client.post("/accounts", headers=headers, json={
        "request_id": str(uuid4()), "label": "Minha conta", "opening_cents": 0, "opening_date": str(today() - timedelta(days=30))}).json()["id"]
    day = today() - timedelta(days=3)
    content = f"Data;Descrição;Valor\n{day:%d/%m/%Y};Compra no débito - LOJA A;-45,90\n".encode()
    preview = client.post("/imports/preview?format=csv", content=content, headers={**headers, "Content-Type": "text/csv"}).json()
    client.post(f"/imports/{preview['id']}/confirm", headers=headers, json={"selected": [0], "account_id": account})
    client.post("/entries", headers=headers, json={"request_id": str(uuid4()), "kind": "expense", "category": "mercado",
                                                   "amount_cents": 1000, "on_date": str(day - timedelta(days=1)), "account_id": account})
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx("LOJA A", -45.9), tx("LOJA B", -10.0), tx("LOJA C", -10.0)]
    connect(client, headers, provider, item)
    state = client.get("/openfinance/items", headers=headers).json()[0]
    assert state["state"] == "choose_account" and len(entries(client, headers)) == 2
    choice = client.put(f"/openfinance/accounts/{bank}", headers=headers, json={"account_id": account})
    assert choice.status_code == 202, choice.text
    review = client.get("/openfinance/reviews", headers=headers).json()
    assert {r["reason"] for r in review} == {"duplicate"} and len(entries(client, headers)) == 2
    assert client.post(f"/openfinance/reviews/{review[0]['id']}", headers=headers, json={"action": "same"}).status_code == 204
    # The same diary entry cannot absorb two bank movements.
    assert client.post(f"/openfinance/reviews/{review[1]['id']}", headers=headers, json={"action": "same"}).status_code == 409
    assert client.post(f"/openfinance/reviews/{review[1]['id']}", headers=headers, json={"action": "separate"}).status_code == 204
    assert sorted(e["amount_cents"] for e in entries(client, headers)) == [1000, 1000, 4590]


def test_deleted_by_owner_stays_deleted_and_category_is_kept(client, provider):
    headers, _ = login(client)
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx("LOJA A", -10.0), tx("LOJA B", -20.0)]
    connect(client, headers, provider, item)
    first, second = sorted(entries(client, headers), key=lambda e: e["amount_cents"])
    assert client.delete(f"/entries/{first['id']}", headers=headers).status_code == 204
    body = {k: second[k] for k in ("request_id", "kind", "amount_cents", "on_date", "account_id", "payment_method")}
    assert client.put(f"/entries/{second['id']}", headers=headers, json={**body, "category": "roupas", "description": "minha nota"}).status_code == 200
    provider.transactions[bank][1]["amount"] = -21.0
    sync_item(item)
    kept = entries(client, headers)
    assert [(e["amount_cents"], e["category"], e["description"]) for e in kept] == [(2100, "roupas", "minha nota")]


def sign(body, stamp=None, secret=SECRET):
    stamp = str(int(time.time()) if stamp is None else stamp)
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"X-Pluggy-Signature": f"t={stamp},v1={digest}", "Content-Type": "application/json"}


def test_webhook_signature_replay_updates_and_deletions(client, provider):
    headers, _ = login(client)
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx("LOJA A", -10.0, days=90), tx("LOJA B", -20.0)]
    connect(client, headers, provider, item)
    old = provider.transactions[bank][0]
    old["amount"] = -15.0
    body = json.dumps({"id": "e1", "eventId": "e1", "event": "transactions/updated", "itemId": item, "transactionIds": [old["id"]]}).encode()
    for bad in ({}, sign(body, secret="outra"), sign(body, int(time.time()) - 301), sign(body + b" "),
                {"X-Pluggy-Signature": "t=1,t=2,v1=" + "0" * 64}, {"X-Pluggy-Signature": "v1=zz"}):
        assert client.post("/openfinance/webhook", content=body, headers=bad).status_code == 401
    assert client.post("/openfinance/webhook", content=body, headers=sign(body)).status_code == 202
    assert sorted(e["amount_cents"] for e in entries(client, headers)) == [1500, 2000]
    calls = len(provider.calls)
    assert client.post("/openfinance/webhook", content=body, headers=sign(body)).status_code == 202
    assert len(provider.calls) == calls  # Replayed event: accepted and ignored.
    gone = json.dumps({"id": "e2", "eventId": "e2", "event": "transactions/deleted", "itemId": item, "transactionIds": [old["id"]]}).encode()
    provider.transactions[bank] = provider.transactions[bank][1:]
    client.post("/openfinance/webhook", content=gone, headers=sign(gone))
    assert [e["amount_cents"] for e in entries(client, headers)] == [2000]
    unknown = json.dumps({"id": "e3", "event": "item/updated", "itemId": str(uuid4())}).encode()
    assert client.post("/openfinance/webhook", content=unknown, headers=sign(unknown)).status_code == 202
    broken = b"[1]"
    assert client.post("/openfinance/webhook", content=broken, headers=sign(broken)).status_code == 400


def test_nobody_reaches_someone_elses_connection(client, provider):
    owner, _ = login(client)
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx("LOJA A", -10.0)]
    intruder, _ = login(client, "intruso@example.com")
    assert client.post("/openfinance/items", headers=intruder, json={"item_id": item}).status_code == 404
    connect(client, owner, provider, item)
    for method, path, body in (("post", f"/openfinance/items/{item}/sync", None), ("delete", f"/openfinance/items/{item}", None),
                               ("put", f"/openfinance/accounts/{bank}", {"account_id": None}),
                               ("post", f"/openfinance/reviews/{uid('LOJA A')}", {"action": "same"}),
                               ("post", "/openfinance/connect-token", {"accepted": True, "item_id": item})):
        assert client.request(method.upper(), path, headers=intruder, json=body).status_code == 404, path
    assert client.get("/openfinance/items", headers=intruder).json() == []
    assert entries(client, intruder) == []
    assert client.post("/openfinance/items", headers=owner, json={"item_id": "../webhooks"}).status_code in {404, 503}


def test_expired_key_failures_and_worker_retry(client, provider):
    headers, _ = login(client)
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx("LOJA A", -10.0)]
    provider.fail["/accounts"] = 503
    connect(client, headers, provider, item)
    assert client.get("/openfinance/items", headers=headers).json()[0]["state"] == "error"
    provider.fail.clear()
    provider.key = "key-2"  # The cached key stopped working: renew once.
    with SessionLocal() as db:
        db.get(PluggyItem, item).requested_at = 1
        db.commit()
    assert run_once() == 1
    assert len(entries(client, headers)) == 1
    provider.items[item].update(status="LOGIN_ERROR", executionStatus="USER_AUTHORIZATION_REVOKED")
    assert sync_item(item) == "waiting"
    assert client.get("/openfinance/items", headers=headers).json()[0]["state"] == "reconnect"
    assert len(entries(client, headers)) == 1


def test_disconnect_keeps_history_and_revokes_until_confirmed(client, provider):
    headers, _ = login(client)
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx("LOJA A", -10.0)]
    connect(client, headers, provider, item)
    provider.fail["/items/" + item] = 503
    assert client.delete(f"/openfinance/items/{item}", headers=headers).status_code == 204
    assert len(entries(client, headers)) == 1 and item in provider.items
    provider.fail.clear()
    run_once()
    assert item not in provider.items
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(PluggyRevocation)) == 0
    # Connecting again creates new identifiers, yet nothing is duplicated.
    again, renewed = provider.bank(reference(user_id()), "conta-nova", item="item-novo", balance=1000.0)
    provider.transactions[renewed] = [tx("LOJA A de novo", -10.0)]
    connect(client, headers, provider, again)
    account = client.get("/accounts", headers=headers).json()
    linked = next(a["id"] for a in account if a["label"] == "Banco Teste · Conta")
    client.put(f"/openfinance/accounts/{renewed}", headers=headers, json={"account_id": linked})
    assert len(entries(client, headers)) == 1


def test_erasing_the_account_revokes_the_bank(client, provider):
    from app.identity_changes import erase

    headers, _ = login(client)
    item, _ = provider.bank(reference(user_id()))
    connect(client, headers, provider, item)
    with SessionLocal() as db:
        erase(db, user_id())
        db.commit()
    run_once()
    assert item not in provider.items


def test_translation_edge_cases():
    account = {"type": "BANK", "currencyCode": "BRL", "taxNumber": None, "owner": None}
    now = today()
    assert translate({"date": "lixo"}, account, now) is None
    assert translate({**tx("a", "NaN")}, account, now) is None
    assert translate({**tx("a", 0)}, account, now) is None
    late = {**tx("a", -1), "date": f"{now}T01:00:00.000Z"}
    assert translate(late, account, now)["on_date"] == str(now - timedelta(days=1))  # Brazilian calendar.
    foreign = {**tx("a", -5), "currencyCode": "USD", "amountInAccountCurrency": -27.5}
    assert translate(foreign, account, now)["amount_cents"] == 2750
    evil = translate({**tx("Compra no débito - <script>alert(1)</script>", -1)}, account, now)
    assert evil["merchant"] == ""


def test_loans_are_summarized():
    value = loan_summary({"productName": "Crédito", "type": "CREDITO_PESSOAL_SEM_CONSIGNACAO", "CET": 1.2,
                          "interestRates": [{"preFixedRate": 1.0, "taxPeriodicity": "YEARLY"}],
                          "installments": {"dueInstallments": 10}, "payments": {"contractOutstandingBalance": 5000.5},
                          "contractNumber": "SEGREDO"})
    assert value["payroll"] is False and abs(value["monthly_percent"] - 5.9463) < 0.001
    assert (value["balance_cents"], value["remaining_installments"]) == (500050, 10) and "SEGREDO" not in str(value)
    assert loan_summary({"type": "CREDITO_PESSOAL_COM_CONSIGNACAO"})["payroll"] is True
    assert loan_summary({"CET": "x"}) is None


def test_client_never_follows_redirects_or_leaks(monkeypatch, caplog):
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/auth":
            return httpx.Response(200, json={"apiKey": "k"})
        return httpx.Response(302, headers={"Location": "https://evil.example"})

    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(settings, "pluggy_client_secret", "super-secret")
    fresh = module.PluggyClient()
    with pytest.raises(module.PluggyError):
        fresh.item(str(uuid4()))
    assert {r.url.host for r in seen} == {"api.pluggy.ai"} and "super-secret" not in caplog.text
    assert parse_qs("after=1") == {"after": ["1"]}


def test_entries_from_open_finance_feed_habits(client, provider):
    headers, _ = login(client)
    last = (today().weekday() - 4) % 7
    item, bank = provider.bank(reference(user_id()))
    provider.transactions[bank] = [tx(f"IFOOD {i}", -60.0, days=last + 7 * i) for i in range(6)]
    connect(client, headers, provider, item)
    found = client.get("/advisor/suggestions", headers=headers).json()["results"]
    assert found[0]["strategy"] == "fast_food" and found[0]["weekday"] == 4
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Entry)) == 6


def test_the_bank_sends_the_person_back_to_the_app(client, provider, monkeypatch):
    headers, _ = login(client)
    ask = lambda **extra: client.post("/openfinance/connect-token", headers=headers, json={"accepted": True, **extra}).status_code
    assert ask() == 200 and provider.token_body["options"]["oauthRedirectUri"] == "caderneta://banco"
    assert ask(return_to="web") == 200 and "oauthRedirectUri" not in provider.token_body["options"]
    assert ask(return_to="https://golpe.example") == 422


def notice(client, item, owner, name="evento"):
    body = json.dumps({"event": "item/created", "eventId": uid(name), "itemId": item, "clientUserId": owner}).encode()
    return client.post("/openfinance/webhook", content=body, headers=sign(body))


def test_a_connection_survives_the_app_closing_at_the_bank(client, provider):
    headers, _ = login(client)
    owner = reference(user_id())
    item, account = provider.bank(owner)
    provider.transactions[account] = [tx("Mercado", 50.0)]
    # Without a recent consent, a notice alone creates nothing.
    assert notice(client, item, owner).status_code == 202 and client.get("/openfinance/items", headers=headers).json() == []
    assert client.post("/openfinance/connect-token", headers=headers, json={"accepted": True}).status_code == 200
    assert notice(client, item, owner, "outro").status_code == 202
    assert [i["id"] for i in client.get("/openfinance/items", headers=headers).json()] == [item]
    assert len(entries(client, headers)) >= 1
    # The app may still arrive later with the same connection.
    connect(client, headers, provider, item)
    assert len(client.get("/openfinance/items", headers=headers).json()) == 1


def test_a_notice_cannot_give_a_connection_to_somebody_else(client, provider):
    headers, _ = login(client)
    bob, _ = login(client, "bob@example.com")
    item, _ = provider.bank(reference(user_id("bob@example.com")))
    assert client.post("/openfinance/connect-token", headers=headers, json={"accepted": True}).status_code == 200
    notice(client, item, reference(user_id()))
    assert client.get("/openfinance/items", headers=headers).json() == client.get("/openfinance/items", headers=bob).json() == []


def test_minors_connect_only_with_the_guardian(client, provider, monkeypatch):
    from app import family
    from app.models import GuardianLink

    headers, _ = login(client)
    adult, _ = login(client, "bob@example.com")
    monkeypatch.setattr(family, "is_minor", lambda profile: bool(profile and profile.user_id == user_id()))
    with SessionLocal() as db:
        link = GuardianLink(id=str(uuid4()), guardian_id=user_id("bob@example.com"), minor_id=user_id(), created_at=1)
        link.data = {"events": []}
        db.add(link)
        db.commit()
    ask = lambda: client.post("/openfinance/connect-token", headers=headers, json={"accepted": True})
    assert ask().status_code == 403 and ask().headers["X-Error-Code"] == "bank_not_allowed"
    url = f"/family/minors/{user_id()}"
    assert client.patch(url, headers=adult, json={"bank_allowed": True}).status_code == 204 and ask().status_code == 200
    item, _ = provider.bank(reference(user_id()))
    connect(client, headers, provider, item)
    # Taking the permission back ends the consent at the provider.
    assert client.patch(url, headers=adult, json={"bank_allowed": False}).status_code == 204
    assert client.get("/openfinance/items", headers=headers).json() == []
    with SessionLocal() as db:
        assert db.get(PluggyRevocation, item)
    assert notice(client, item, reference(user_id()), "tarde").status_code == 202
    assert client.get("/openfinance/items", headers=headers).json() == []
