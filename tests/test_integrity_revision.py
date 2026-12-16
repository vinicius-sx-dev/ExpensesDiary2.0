import io

from pypdf import PdfReader, PdfWriter

from test_bank_statement_uploads import pdf
from test_security_finance import login
from test_statement_imports import upload


def test_confirming_a_subset_keeps_other_rows_available(client):
    headers, _ = login(client)
    path = "/imports/" + upload(client, headers).json()["id"]
    for _ in range(2):
        result = client.post(path + "/confirm", headers=headers, json={"selected": [0]})
        assert result.status_code == 200
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    assert [row["index"] for row in response.json()["rows"]] == [1]
    assert client.post(path + "/confirm", headers=headers, json={"selected": [1]}).status_code == 200
    assert len(client.get("/entries", headers=headers).json()) == 2


def test_mixed_pdf_never_returns_a_partial_preview(client):
    headers, _ = login(client)
    original = pdf(["Data       Valor", "01/01/2025       -12,00"])
    writer = PdfWriter()
    writer.add_page(PdfReader(io.BytesIO(original)).pages[0])
    writer.add_blank_page(width=500, height=500)
    output = io.BytesIO()
    writer.write(output)
    result = client.post("/imports/preview?institution=NUBANK&format=pdf",
                         headers={**headers, "Content-Type": "application/pdf"}, content=output.getvalue())
    assert result.status_code == 422
    assert result.headers["X-Error-Code"] == "missing_text_layer"


def test_generic_bank_without_profile(client):
    headers, _ = login(client)
    result = client.post("/imports/preview?format=csv", headers={**headers, "Content-Type": "text/csv"},
                         content=b"Data;Valor\n2025-01-01;-12,30\n")
    assert result.status_code == 200
    row, = result.json()["rows"]
    assert (row["amount_cents"], row["kind"]) == (1230, "expense")


def test_account_transfer_has_no_income_or_consumption(client):
    from uuid import uuid4
    h, _ = login(client)
    other, _ = login(client, "other@example.com")
    account = client.post("/accounts", headers=h, json={
        "request_id": str(uuid4()), "label": "Reserva", "opening_date": "2025-01-01",
        "opening_cents": 70000,
    }).json()["id"]
    body = {"request_id": str(uuid4()), "source_id": account, "destination_id": None,
            "amount_cents": 50000, "on_date": "2025-01-02"}
    assert client.post("/accounts/transfers", headers=other, json=body).status_code == 404
    for _ in range(2):
        assert client.post("/accounts/transfers", headers=h, json=body).status_code == 201
    balances = client.get("/accounts", headers=h).json()
    assert [b["available_cents"] for b in balances] == [50000, 20000]
    report = client.get("/reports/weekly", headers=h).json()
    assert report["available_cents"] == 70000
    assert report["income_cents"] == report["expense_cents"] == 0


def test_partial_refund_adjusts_consumption_and_budget_once(client):
    from uuid import uuid4
    from test_security_finance import entry
    h, _ = login(client)
    purchase = client.post("/entries", headers=h, json=entry(10000)).json()
    path = f"/entries/{purchase['id']}/refunds"
    payload = {"amount_cents": 4000, "on_date": purchase["on_date"], "request_id": str(uuid4())}
    for _ in range(2):
        assert client.post(path, headers=h, json=payload).status_code == 201
    assert client.post(path, headers=h, json={**payload, "request_id": str(uuid4()), "amount_cents": 6001}).status_code == 409
    report = client.get("/reports/weekly", headers=h).json()
    assert report["income_cents"] == 0
    assert report["categories"][0]["amount_cents"] == report["expense_cents"] == 6000
    assert report["available_cents"] == -6000
    assert client.delete(f"/entries/{purchase['id']}", headers=h).status_code == 409


def test_scoped_ofx_identity_cannot_be_forced_twice(client):
    h, _ = login(client)
    doc = b"<OFX><STMTRS><CURDEF>BRL</CURDEF><BANKACCTFROM><BANKID>001</BANKID><ACCTID>fixture-only</ACCTID></BANKACCTFROM><BANKTRANLIST><STMTTRN><DTPOSTED>20250101</DTPOSTED><TRNAMT>-10.00</TRNAMT><FITID>synthetic-01</FITID></STMTTRN></BANKTRANLIST></STMTRS></OFX>"
    url = "/imports/preview?format=ofx"
    headers = {**h, "Content-Type": "application/x-ofx"}
    first = client.post(url, headers=headers, content=doc).json()
    assert client.post(f"/imports/{first['id']}/confirm", headers=h, json={"selected":[0]}).status_code == 200
    other = client.post(url, headers=headers, content=doc+b"\n").json()
    assert other["rows"][0]["verified_duplicate"]
    assert "source_identity" not in other["rows"][0]
    result = client.post(f"/imports/{other['id']}/confirm", headers=h, json={"selected":[0],"allow_duplicates":True})
    assert result.status_code == 409


def test_draft_is_tenant_bound_versioned_and_does_not_extend_expiry(client):
    h, _ = login(client)
    other, _ = login(client, "other@example.com")
    p = upload(client, h).json()
    path = f"/imports/{p['id']}"
    draft = {"version":0, "selected":[1], "classifications":[]}
    assert client.put(path+"/draft", headers=other, json=draft).status_code == 404
    assert client.put(path+"/draft", headers=h, json=draft).status_code == 200
    assert client.put(path+"/draft", headers=h, json=draft).status_code == 409
    restored = client.get(path, headers=h).json()
    assert restored["draft"]["selected"] == [1]
    assert restored["expires_at"] == p["expires_at"]


def test_ambiguous_amounts_fail_closed_and_generic_pdf_keeps_empty_columns():
    import pytest
    from app.statement_parser import InvalidStatement, layout_rows, table, ALIASES, parse
    for body in [b"data;valor\n2025-01-01;1R$2", b"data;valor;credito\n2025-01-01;12;30"]:
        with pytest.raises(InvalidStatement):
            parse(body, "csv")
    lines = ["Data          Credito       Debito", "01/01/2025    10,00",
             "02/01/2025                  12,50"]
    assert [(r["kind"],r["amount_cents"]) for r in table(layout_rows(lines, ALIASES))] == [
        ("income",1000), ("expense",1250),
    ]
