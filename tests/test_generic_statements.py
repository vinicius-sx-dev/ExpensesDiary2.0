"""Synthetic lines that imitate common structures. They are not real bank exports."""
from datetime import timedelta

import pytest
from test_security_finance import login

from app.classification import suggest
from app.merchant_text import merchant_from
from app.schemas import today
from app.statement_generic import read_lines
from app.statement_ocr import read_receipt
from app.statement_parser import InvalidStatement, parse


def brief(rows):
    return [(r["on_date"], r["kind"], r["amount_cents"], r.get("context", {}).get("merchant")) for r in rows]


def test_grouped_days_use_section_totals():
    rows = read_lines("""Nu Pagamentos
Total de entradas +1.500,00
01 NOV 2026 Total de entradas + 1.500,00
Transferência recebida pelo Pix   FULANA DE TAL   1.500,00
02 NOV 2026 Total de saídas - 75,90
Compra no débito   HAMBURGUERIA DO ZE   45,90
Transferência enviada pelo Pix   FULANO DE TAL - •••.123.456-••   30,00""".splitlines())
    assert brief(rows) == [
        ("2026-11-01", "income", 150000, None),
        ("2026-11-02", "expense", 4590, "HAMBURGUERIA DO ZE"),
        ("2026-11-02", "expense", 3000, None),
    ]
    assert "totals_mismatch" not in rows.notes and "FULAN" not in str(rows)


def test_missing_line_is_reported_by_section_total():
    rows = read_lines(["02 NOV 2026 Total de saídas - 75,90", "Compra no débito LOJA 45,90"])
    assert rows.notes["totals_mismatch"] == 1


def test_running_balance_proves_direction_and_short_dates():
    rows = read_lines("""período 01/11/2026 a 30/11/2026
01/11 SALDO ANTERIOR 1.000,00
02/11 LANCAMENTO XPTO 100,00 900,00
03/11 LANCAMENTO XPTO 50,00 950,00
04/11 LANCAMENTO XPTO 10,00 999,00""".splitlines())
    assert [(r["kind"], r["amount_cents"]) for r in rows] == [("expense", 10000), ("income", 5000)]
    assert rows.notes["unread_lines"] == 1


def test_descending_statement_and_suffixes():
    rows = read_lines("""03/11/2026 ITEM A 50,00 950,00
02/11/2026 ITEM B 100,00 900,00
01/11/2026 ITEM C 20,00 C 1.000,00""".splitlines())
    assert [r["kind"] for r in rows] == ["income", "expense", "income"]
    rows = read_lines(["01/11/2026 PAGTO LUZ 45,90-", "02/11/2026 CREDITO 10,00 C", "03/11/2026 TARIFA 1,00 D"])
    assert [r["kind"] for r in rows] == ["expense", "income", "expense"]


def test_card_bill_direction_and_payment():
    rows = read_lines("""Fatura com vencimento 10/12/2026
Limite total 5.000,00
Emissão 01/12/2026
05/11 Pagamento em 05 NOV -500,00
12/11 IFD*HAMBURGUERIA 45,90
13/11 MAGAZINE EXEMPLO PARC 02/10 100,00
14/11 ESTORNO LOJA 20,00""".splitlines())
    assert [(r["kind"], r["amount_cents"]) for r in rows] == [
        ("income", 50000), ("expense", 4590), ("expense", 10000), ("income", 2000)]
    assert rows[0]["review_reason"] == "card_payment"
    assert rows[1]["context"]["merchant"] == "iFood"
    assert rows[2]["context"]["merchant"] == "MAGAZINE EXEMPLO"


@pytest.mark.parametrize("lines", [
    ["02/11 LOJA -10,00"],  # No year anywhere in the document.
    ["02/11/2026 ITEM SEM SENTIDO 10,00"],  # Unproven direction.
    ["31/12/2999 LOJA -10,00"],
    ["texto sem movimentos"],
])
def test_unproven_documents_are_rejected(lines):
    with pytest.raises(InvalidStatement):
        read_lines(lines)


def test_nubank_card_csv_and_tolerated_rows():
    rows = parse(b"date,title,amount\n2026-11-04,Ifood *Loja,45.90\n2026-11-05,Pagamento recebido,-500.00\n", "csv", "NUBANK")
    assert [r["kind"] for r in rows] == ["expense", "income"]
    assert rows[1]["review_reason"] == "card_payment"
    rows = parse("Data;Lançamento;Valor\n04/11/2026;Compra no débito - FARMACIA TOTAL;-45,90\n04/11/2026;SALDO DO DIA;1.000,00\n".encode(), "csv", "ITAU")
    assert len(rows) == 1 and rows.notes["summary_rows"] == 1
    assert rows[0]["context"]["merchant"] == "FARMACIA TOTAL"


def test_unknown_csv_headers_need_balance_proof():
    good = b"quando;o que;quanto;restou\n01/11/2026;A loja;-10,00;90,00\n02/11/2026;B loja;-20,00;70,00\n"
    assert [r["amount_cents"] for r in parse(good, "csv")] == [1000, 2000]
    with pytest.raises(InvalidStatement):
        parse(good.replace(b"70,00", b"71,00"), "csv")


@pytest.mark.parametrize("text,expected", [
    ("Transferência enviada pelo Pix - JOAO DA SILVA - •••.123.456-••", ""),
    ("Transferência enviada pelo Pix - PADARIA MODELO LTDA - 12.345.678/0001-90 - BANCO", "PADARIA MODELO LTDA"),
    ("Compra no débito - LOJA 12.345.678/0001-90", "LOJA"),
    ("COMPRA CARTAO DEBITO MERCADO SOL", "MERCADO SOL"),
    ("Compra no débito - <script>", ""),
])
def test_people_and_documents_are_not_kept(text, expected):
    assert merchant_from(text) == expected


@pytest.mark.parametrize("merchant,category", [
    ("iFood", "delivery"), ("Uber", "aplicativo"), ("Uber Eats", "delivery"), ("Netflix", "streaming"),
    ("Steam", "jogos"), ("Posto Shell", "gasolina"), ("Hamburgueria do Zé", "restaurante"),
    ("Tuberculo", "outros"), ("Loja Qualquer", "outros"),
])
def test_known_merchants(merchant, category):
    assert suggest({"kind": "expense", "context": {"merchant": merchant}}, {})["category"] == category


def test_receipt_reader():
    item, _ = read_receipt(["MERCADO SOL LTDA", "CNPJ 12.345.678/0001-90", "001 PAO 8,90", "VALOR TOTAL R$ 27,35",
                            "Valor aprox. tributos 3,00", "CARTAO 27,35", "04/11/2026 18:32"])
    assert (item["amount_cents"], item["kind"], item["on_date"]) == (2735, "expense", "2026-11-04")
    with pytest.raises(InvalidStatement):
        read_receipt(["CUPOM FISCAL", "TOTAL 10,00", "TOTAL 11,00", "04/11/2026"])


def test_unreviewed_friday_import_becomes_habit(client):
    headers, _ = login(client)
    goal = client.post("/goals", headers=headers, json={
        "title": "Carro", "target_cents": 3_000_000, "deadline": str(today() + timedelta(days=700))}).json()
    friday = today() - timedelta(days=(today().weekday() - 4) % 7)
    lines = "".join(f"{friday - timedelta(weeks=i):%d/%m/%Y},-45.90,{i},Compra no débito - HAMBURGUERIA DO ZE\n" for i in range(8))
    preview = client.post("/imports/preview?format=csv&institution=NUBANK",
                          headers={**headers, "Content-Type": "text/csv"},
                          content=("Data,Valor,Identificador,Descrição\n" + lines).encode()).json()
    assert client.post(f"/imports/{preview['id']}/confirm", headers=headers,
                       json={"selected": [r["index"] for r in preview["rows"]]}).status_code == 200
    found = client.get("/advisor/patterns", params={"goal_id": goal["id"]}, headers=headers).json()["patterns"][0]
    assert (found["strategy"], found["weekday"], found["confirmed"]) == ("fast_food", 4, False)
    recurring = client.get("/advisor/recurrences", headers=headers).json()["results"]
    assert recurring[0]["merchant"] == "HAMBURGUERIA DO ZE" and recurring[0]["cadence"] == "weekly"
