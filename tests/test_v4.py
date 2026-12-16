from uuid import uuid4
from sqlalchemy import select, event
from app.db import engine, SessionLocal
from app.models import User
from app.projection import rebuild
from app.schemas import today
from test_security_finance import login, entry


def test_compensations(client):
    h, _ = login(client)
    other, _ = login(client, "other@example.com")

    def post(url, **data):
        response = client.post(
            url, headers=h, json={"request_id": str(uuid4()), "on_date": str(today()), **data}
        )
        assert response.status_code == 201, response.text
        return response.json()

    a = client.post(
        "/accounts",
        headers=h,
        json=dict(
            request_id=str(uuid4()), label="Banco", opening_date=str(today()), opening_cents=10000
        ),
    ).json()["id"]
    transfer = post("/accounts/transfers", source_id=a, destination_id=None, amount_cents=5000)
    purchase = client.post("/entries", headers=h, json=entry(500)).json()
    refund = post(f"/entries/{purchase['id']}/refunds", amount_cents=300)
    for kind, row in [("transfer", transfer), ("refund", refund)]:
        url = f"/reversals/{kind}/{row['id']}"
        body = dict(request_id=str(uuid4()), reason="Correção", on_date=str(today()))
        assert client.post(url, headers=other, json=body).status_code == 404
        result = client.post(url, headers=h, json=body)
        assert result.status_code == 201, result.text
        assert client.post(url, headers=h, json=body).json() == result.json()
        assert (
            client.post(url, headers=h, json={**body, "request_id": str(uuid4())}).status_code
            == 409
        )
    assert [r["available_cents"] for r in client.get("/accounts", headers=h).json()] == [
        -500,
        10000,
    ]
    report = client.get("/reports/weekly", headers=h).json()
    assert (report["available_cents"], report["expense_cents"]) == (9500, 500)
    assert len(client.get("/movements/page", headers=h).json()["items"]) == 5
    goal = client.post("/goals", headers=h, json={"title": "Reserva"}).json()
    url = f"/goals/{goal['id']}"
    post(url + "/contributions", amount_cents=600, account_id=a)
    post(url + "/withdrawals", amount_cents=200, account_id=a)
    assert [r["available_cents"] for r in client.get("/accounts", headers=h).json()] == [-500, 9600]
    assert client.get(url + "/contributions/page", headers=h).json()["items"][0]["account_id"] == a
    assert client.get("/goals/page", headers=h).json()["items"][0]["saved_cents"] == 400
    with SessionLocal() as db:
        rebuild(db, db.scalar(select(User.id).order_by(User.id)), verify=True)


def test_cursor_scoped(client):
    h, _ = login(client)
    other, _ = login(client, "another@example.com")
    for i in range(3):
        assert client.post("/entries", headers=h, json=entry(i + 1)).status_code == 201
    for url in ("/movements/page", "/entries/page"):
        token = client.get(url, headers=h, params={"limit": 1}).json()["next_cursor"]
        assert client.get(url, headers=other, params={"cursor": token}).status_code == 422
        assert (
            client.get(url, headers=h, params={"cursor": token, "end": str(today())}).status_code
            == 422
        )
        assert len(client.get(url, headers=h, params={"cursor": token}).json()["items"]) == 2


def test_import_maintenance_no_sql():
    import importlib

    calls = []

    def observe(*args):
        calls.append(1)

    event.listen(engine, "before_cursor_execute", observe)
    try:
        import app.maintenance as maintenance

        importlib.reload(maintenance)
        assert not calls
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    maintenance.run()
    maintenance.run()
