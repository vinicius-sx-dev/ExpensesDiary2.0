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
