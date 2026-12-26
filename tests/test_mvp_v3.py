from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest

from app.goal_projection import project_goal
from app.schemas import today
from test_security_finance import entry, login


def test_withdrawal_preserves_cash_and_future_reserve(client):
    headers, _ = login(client)
    outsider, _ = login(client, "outside@example.com")
    yesterday = today() - timedelta(days=1)
    assert client.post("/entries", headers=headers, json=entry(
        300_000, kind="income", category="salario", on_date=str(yesterday),
    )).status_code == 201
    goal = client.post("/goals", headers=headers, json={
        "title": "Reserva", "target_cents": 120_000,
        "deadline": str(today() + timedelta(days=150)), "planned_monthly_cents": 15_000,
    }).json()

    def movement(cents, day):
        return {"request_id": str(uuid4()), "amount_cents": cents, "on_date": str(day)}

    url = f"/goals/{goal['id']}"
    contribution = client.post(url + "/contributions", headers=headers, json=movement(30_000, yesterday))
    assert contribution.status_code == 201, contribution.text
    request = movement(10_000, today())
    path = url + "/withdrawals"
    assert client.post(path, headers=outsider, json=request).status_code == 404
    first = client.post(path, headers=headers, json=request)
    assert first.status_code == 201, first.text
    assert client.post(path, headers=headers, json=request).json() == first.json()
    assert client.post(path, headers=headers, json={**request, "amount_cents": 9_999}).status_code == 409
    assert client.post(path, headers=headers, json=movement(20_001, yesterday)).status_code == 409
    assert client.delete(f"/contributions/{contribution.json()['id']}", headers=headers).status_code == 409
    assert client.delete(url, headers=headers).status_code == 409
    report = client.get("/reports/weekly", headers=headers).json()
    assert report["recorded_total_cents"] == 300_000
    assert report["available_cents"] == 280_000
    assert report["reserved_total_cents"] == report["goals"][0]["saved_cents"] == 20_000
    assert report["withdrawn_cents"] == 10_000
    assert report["expense_cents"] == 0
    assert client.get("/accounts", headers=headers).json()[0]["available_cents"] == 280_000
    assert any(row["kind"] == "withdrawal" for row in client.get("/movements/page", headers=headers).json()["items"])


def test_projection_uses_real_payment_dates():
    as_of = date(2025, 1, 28)
    result = project_goal(120_000, 20_000, date(2025, 6, 28), 15_000, 28, as_of)
    assert result["periods_until_deadline"] == 5
    assert result["monthly_required_cents"] == 20_000
    assert result["estimated_completion_date"] == "2025-08-28"
    assert result["shortfall_at_deadline_cents"] == 25_000
    assert project_goal(1_000, 0, as_of, 0, 28, as_of)["estimated_completion_date"] is None
    assert project_goal(1_000, 1_000, as_of, 0, 28, as_of)["monthly_required_cents"] == 0


def xlsx(amount, *, formula=False, external=False):
    def text(ref, value):
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'

    head = text("A1", "Data") + text("B1", "Valor") + text("C1", "Tipo")
    cells = text("A2", str(today())) + text("B2", amount) + text("C2", "Saída")
    if formula:
        cells = text("A2", str(today())) + '<c r="B2"><f>1+1</f><v>2</v></c>' + text("C2", "Saída")
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    data = BytesIO()
    with ZipFile(data, "w") as doc:
        doc.writestr("[Content_Types].xml", "<Types/>")
        doc.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}"><sheets><sheet name="Movimentos"/></sheets></workbook>')
        doc.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData>'
                     f'<row r="1">{head}</row><row r="2">{cells}</row></sheetData></worksheet>')
        if external:
            doc.writestr("xl/_rels/workbook.xml.rels", '<Relationships>'
                         '<Relationship TargetMode="External" Target="https://example.invalid"/>'
                         '</Relationships>')
    return data.getvalue()


@pytest.mark.parametrize(("fmt", "status"), [("xlsx", 200), ("txt", 200), ("ambiguous", 422),
                                             ("formula", 422), ("external", 422)])
def test_document_upload_requires_valid_evidence(client, fmt, status):
    headers, _ = login(client)
    if fmt == "txt":
        content = f"Data\tValor\tTipo\n{today()}\t12,34\tSaída".encode()
    else:
        content = xlsx("1.234" if fmt == "ambiguous" else "12,34",
                       formula=fmt == "formula", external=fmt == "external")
    ext = "txt" if fmt == "txt" else "xlsx"
    response = client.post("/imports/preview", params={"format": ext}, content=content,
                           headers={**headers, "Content-Type": "application/octet-stream"})
    assert response.status_code == status, response.text
    if status == 200:
        item = response.json()["rows"][0]
        assert item["amount_cents"] == 1234 and item["kind"] == "expense"
    assert client.get("/entries", headers=headers).json() == []


def test_period_compares_equal_windows_and_preserves_refund_direction(client):
    headers, _ = login(client)
    yesterday = today() - timedelta(days=1)
    purchase = client.post("/entries", headers=headers, json=entry(
        10_000, on_date=str(yesterday),
    )).json()
    refund = client.post(f"/entries/{purchase['id']}/refunds", headers=headers, json={
        "request_id": str(uuid4()), "amount_cents": 2_500, "on_date": str(today()),
    })
    assert refund.status_code == 201
    result = client.get("/reports/period", params={"start": today(), "end": today()},
                        headers=headers).json()
    assert result["days"] == 1 and result["previous"]["start"] == str(yesterday)
    assert result["expense_cents"] == -2_500 and result["income_cents"] == 0
    assert result["previous"]["expense_cents"] == 10_000


def test_recurrence_checks_calendar_and_tenant(client):
    headers, _ = login(client)
    other, _ = login(client, "recurrence@example.com")
    as_of = today()
    month = as_of.year * 12 + as_of.month - 1
    from calendar import monthrange

    for index, cents in zip(range(month - 3, month), (1_500, 1_600, 1_750)):
        year, month_index = divmod(index, 12)
        day = date(year, month_index + 1, monthrange(year, month_index + 1)[1])
        created = client.post("/entries", headers=headers, json=entry(
            cents, on_date=str(day), context={"merchant": "Loja 2"},
        ))
        assert created.status_code == 201, created.text
    result = client.get("/advisor/recurrences", headers=headers).json()["results"]
    assert len(result) == 1
    assert result[0]["cadence"] == "monthly" and result[0]["median_cents"] == 1_600
    assert client.get("/advisor/recurrences", headers=other).json()["results"] == []


def test_pending_registration_leaves_email_available_until_device_verifies(client):
    from app.db import SessionLocal
    from app.models import User
    from sqlalchemy import select

    email = "owner@example.com"
    abandoned = {"X-Device-ID": str(uuid4())}
    assert client.post("/auth/register", headers=abandoned, json={
        "name": "Abandoned", "email": email, "password": "first signup password", "birth_date": "1990-05-10",
    }).status_code == 202
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.email == email)) is None
    owner, _ = login(client, email)
    assert client.get("/auth/me", headers=owner).json()["name"] == "Test User"
    assert client.post("/auth/login", headers=abandoned, json={
        "email": email, "password": "first signup password",
    }).status_code == 401


def test_password_reset_is_purpose_and_device_bound_and_revokes_sessions(client):
    headers, pair = login(client)
    device = {"X-Device-ID": headers["X-Device-ID"]}
    reset = client.post("/auth/password-reset/request", headers=device,
                        json={"email": "alice@example.com"})
    assert reset.status_code == 202
    code = client.sent[-1][1]
    challenge = {"challenge_id": reset.json()["challenge_id"], "code": code}
    assert client.post("/auth/verify", headers=device, json=challenge).status_code == 401
    payload = {**challenge, "password": "replacement password"}
    confirm = "/auth/password-reset/confirm"
    assert client.post(confirm, headers={"X-Device-ID": str(uuid4())}, json=payload).status_code == 401
    assert client.post(confirm, headers=device, json=payload).status_code == 204
    assert client.post(confirm, headers=device, json=payload).status_code == 401
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.post("/auth/refresh", headers=device, json={"refresh_token": pair["refresh_token"]}).status_code == 401
    assert client.post("/auth/login", headers=device, json={
        "email": "alice@example.com", "password": "replacement password",
    }).status_code == 200


def test_recipe_collection_contains_no_unverified_prices(client):
    headers, _ = login(client)
    result = client.get("/advisor/recipes", headers=headers).json()
    items = result["results"]
    assert result["version"] == 1 and len(items) == len({item["id"] for item in items}) == 60
    assert all(item["ingredients"] and item["steps"] and item["portion_cents"] is None for item in items)
    burger = client.get("/advisor/recipes", params={"kind": "burger"}, headers=headers).json()["results"]
    assert len(burger) == 3 and all(item["kind"] == "burger" for item in burger)


def test_movement_cursor_does_not_shift_when_new_row_is_inserted(client):
    headers, _ = login(client)
    for cents in (100, 200, 300):
        assert client.post("/entries", headers=headers, json=entry(cents, description="Café")).status_code == 201
    url = "/movements/page"
    params = {"limit": 1, "text": "Café"}
    first = client.get(url, headers=headers, params=params).json()
    assert first["items"][0]["amount_cents"] == 300
    assert client.post("/entries", headers=headers, json=entry(400, description="Café")).status_code == 201
    second = client.get(url, headers=headers, params={**params, "cursor": first["next_cursor"]}).json()
    assert second["items"][0]["amount_cents"] == 200
    third = client.get(url, headers=headers, params={**params, "cursor": second["next_cursor"]}).json()
    assert third["items"][0]["amount_cents"] == 100 and third["next_cursor"] is None
    assert client.get(url, headers=headers, params={"cursor": "broken"}).status_code == 422


def test_planning_goal_has_no_invented_amount_or_date(client):
    headers, _ = login(client)
    created = client.post("/goals", headers=headers, json={"title": "Viagem"})
    assert created.status_code == 201, created.text
    assert created.json()["target_cents"] is None and created.json()["deadline"] is None
    assert client.get("/goals", headers=headers).json() == []
    drafts = client.get("/goals?include_planning=true", headers=headers).json()
    assert len(drafts) == 1 and drafts[0]["saved_cents"] == 0
    assert client.get("/reports/weekly", headers=headers).json()["goals"] == []


def test_printed_ocr_requires_independent_values_before_posting(client, monkeypatch):
    from pathlib import Path

    from PIL import Image, ImageDraw, ImageFont
    from app.config import settings

    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
    if not Path("/usr/bin/tesseract").exists() or not font_path.exists():
        pytest.skip("Requires Tesseract and the DejaVu Mono fixture font")
    image = Image.new("RGB", (1000, 420), "white")
    font = ImageFont.truetype(str(font_path), 48)
    draw = ImageDraw.Draw(image)
    for index, text in enumerate(("DATA VALOR BRL", "2025-01-05 -12,34", "2025-01-06 +45,60", "2025-01-07 -8,90")):
        draw.text((70, 50 + index * 80), text, font=font, fill="black")
    raw = BytesIO()
    image.save(raw, format="PNG")
    headers, _ = login(client)
    query = {"params": {"format": "png"}, "content": raw.getvalue(),
             "headers": {**headers, "Content-Type": "image/png"}}
    assert client.post("/imports/preview", **query).status_code == 415
    monkeypatch.setattr(settings, "statement_ocr_enabled", True)
    preview = client.post("/imports/preview", **query)
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert [(r["amount_cents"], r["kind"]) for r in result["rows"]] == [
        (1234, "expense"), (4560, "income"), (890, "expense"),
    ]
    assert all(r["ocr_evidence"]["page"] == 1 for r in result["rows"])
    path = f"/imports/{result['id']}/confirm"
    assert client.post(path, headers=headers, json={"selected": [0]}).status_code == 422
    review = {"index": 0, "on_date": "2025-01-05", "kind": "expense", "amount_cents": 1284}
    assert client.post(path, headers=headers, json={
        "selected": [0], "ocr_reviews": [review],
    }).status_code == 422
    assert client.get("/entries", headers=headers).json() == []
    review["amount_cents"] = 1234
    assert client.post(path, headers=headers, json={
        "selected": [0], "ocr_reviews": [review],
    }).json()["imported_count"] == 1
    assert len(client.get(f"/imports/{result['id']}", headers=headers).json()["rows"]) == 2


def test_monthly_goal_reminder_deduplicates(client):
    from datetime import datetime
    from sqlalchemy import select
    from app.advisor.notifications import ZONE, schedule
    from app.db import SessionLocal
    from app.models import Notification, User

    headers, _ = login(client)
    goal = client.post("/goals", headers=headers, json={
        "title": "Meta mensal", "target_cents": 120_000,
        "deadline": str(today() + timedelta(days=90)), "contribution_day": 15,
    }).json()
    prefs = client.put("/advisor/preferences", headers=headers, json={
        "selected_goal_id": goal["id"], "goal_reminders_enabled": True,
        "notifications_enabled": True,
    })
    assert prefs.status_code == 200
    now = datetime.combine(today(), datetime.min.time(), tzinfo=ZONE)
    with SessionLocal() as db:
        uid = db.scalar(select(User.id))
    schedule(uid, now)
    schedule(uid, now)
    with SessionLocal() as db:
        reminders = db.scalars(select(Notification)).all()
        assert len(reminders) == 1 and reminders[0].data["kind"] == "goal_reminder"
        assert datetime.fromtimestamp(reminders[0].due_at, ZONE).day == 15


def test_account_revisions_preserve_idempotency_balances_and_isolation(client):
    owner, _ = login(client)
    guest, _ = login(client, "account-guest@example.com")
    opening = {"request_id": str(uuid4()), "label": "Dinheiro", "opening_cents": 25000,
               "opening_date": str(today())}
    account = client.post("/accounts", headers=owner, json=opening).json()
    url = f"/accounts/{account['id']}"
    edit = {**opening, "request_id": str(uuid4()), "label": "Carteira antiga",
            "archived": True, "version": 0}
    first = client.patch(url, headers=owner, json=edit)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1
    assert client.patch(url, headers=owner, json=edit).json() == first.json()
    assert client.patch(url, headers=owner, json={**edit, "request_id": str(uuid4())}).status_code == 409
    assert client.patch(url, headers=guest, json=edit).status_code == 404
    assert client.post("/accounts", headers=owner, json=opening).json() == account
    assert len(client.get("/accounts", headers=owner).json()) == 1
    archived = client.get("/accounts", headers=owner, params={"include_archived": True}).json()[1]
    assert archived["archived"] and archived["available_cents"] == 25000
    history = client.get(url + "/history", headers=owner).json()
    assert history[0]["before"]["label"] == "Dinheiro" and history[0]["after"]["archived"]
    assert client.get(url + "/history", headers=guest).status_code == 404
    assert client.post("/entries", headers=owner, json=entry(account_id=account["id"])).status_code == 409
    assert client.get("/reports/weekly", headers=owner).json()["recorded_total_cents"] == 25000


def test_export_has_tenant_isolation_and_spreadsheet_safety(client):
    import json

    owner, _ = login(client)
    other, _ = login(client, "export-other@example.com")
    assert client.post("/entries", headers=owner, json=entry(55, description="  =1+1")).status_code == 201
    assert client.post("/entries", headers=other, json=entry(66, description="Private other tenant")).status_code == 201
    csv_export = client.get("/privacy/export?format=csv", headers=owner).json()
    assert csv_export["mime"] == "text/csv" and "'  =1+1" in csv_export["content"]
    assert "Private other tenant" not in csv_export["content"]
    result = client.get("/privacy/export", headers=owner).json()
    data = json.loads(result["content"])
    assert data["profile"]["email"] == "alice@example.com"
    assert [row["amount_cents"] for row in data["movements"]] == [55]
    assert "refresh_hash" not in result["content"] and "password_hash" not in result["content"]


def test_queue_reclaims_lease_and_is_tenant_scoped(client, monkeypatch):
    from PIL import Image, ImageDraw, ImageFont
    from pathlib import Path
    from sqlalchemy import select
    from app.config import settings
    from app.db import SessionLocal
    from app.import_jobs import claim_job
    from app.models import StatementJob
    from app.statement_job_worker import run_once

    font_file = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
    if not Path("/usr/bin/tesseract").is_file() or not font_file.is_file():
        pytest.skip("Requires Tesseract and the DejaVu Mono fixture font")
    image = Image.new("RGB", (950, 320), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(font_file), 48)
    draw.text((60, 45), "DATA VALOR BRL", font=font, fill="black")
    draw.text((60, 125), "2025-01-05 -12,34", font=font, fill="black")
    raw = BytesIO()
    image.save(raw, format="PNG")
    headers, _ = login(client)
    outsider, _ = login(client, "ocr-other@example.com")
    monkeypatch.setattr(settings, "statement_ocr_enabled", True)
    query = {"params": {"format": "png", "queued": "true"}, "content": raw.getvalue(),
             "headers": {**headers, "Content-Type": "image/png"}}
    created = client.post("/imports/preview", **query)
    assert created.status_code == 202, created.text
    job_id = created.json()["job_id"]
    assert client.post("/imports/preview", **query).json()["job_id"] == job_id
    path = f"/imports/jobs/{job_id}"
    assert client.get(path, headers=outsider).status_code == 404
    assert client.delete(path, headers=outsider).status_code == 404
    assert claim_job().id == job_id
    with SessionLocal() as db:
        job = db.scalar(select(StatementJob))
        assert job.attempts == 1 and job.payload != raw.getvalue()
        job.lease_until = 0  # Simulate loss of the worker after acquiring a lease.
        db.commit()
    assert run_once()
    ready = client.get(path, headers=headers).json()
    assert ready["status"] == "ready"
    assert client.get(f"/imports/{ready['preview_id']}", headers=headers).status_code == 200
    with SessionLocal() as db:
        job = db.scalar(select(StatementJob))
        assert job.attempts == 2 and job.payload == b""
    assert client.get("/entries", headers=headers).json() == []


def test_opposing_transfer_receipts_create_one_transfer(client):
    headers, _ = login(client)
    account_id = client.post("/accounts", headers=headers, json={
        "request_id": str(uuid4()), "label": "Destino", "opening_cents": 0, "opening_date": str(today()),
    }).json()["id"]

    def preview(value):
        data = ("Data;Valor;Descricao\n" + str(today()) + ";" + value +
                ";Transferência entre contas próprias\n").encode()
        rsp = client.post("/imports/preview", params={"format": "csv"}, content=data,
                          headers={**headers, "Content-Type": "text/csv"})
        assert rsp.status_code == 200, rsp.text
        return f"/imports/{rsp.json()['id']}/confirm"

    outgoing = preview("-15,00")
    assert client.post(outgoing, headers=headers, json={
        "selected": [0], "links": [{"index": 0, "counterpart_account_id": account_id}],
    }).status_code == 200
    incoming = preview("+15,00")
    source = client.get("/accounts/transfers/matches", headers=headers, params={
        "kind": "income", "account_id": account_id, "on_date": today(), "amount_cents": 1500,
    }).json()
    assert len(source) == 1
    assert client.post(incoming, headers=headers, json={
        "selected": [0], "account_id": account_id, "links": [{"index": 0, "counterpart_account_id": None}],
    }).status_code == 409
    confirmed = client.post(incoming, headers=headers, json={
        "selected": [0], "account_id": account_id, "links": [{"index": 0, "transfer_id": source[0]["id"]}],
    })
    assert confirmed.status_code == 200, confirmed.text
    moves = client.get("/movements/page", headers=headers).json()["items"]
    assert len(moves) == 1 and moves[0]["kind"] == "transfer"
    balances = client.get("/accounts", headers=headers).json()
    assert [row["available_cents"] for row in balances] == [-1500, 1500]
