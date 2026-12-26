"""Statement structures of each bank, rebuilt with invented data and read as real PDF files."""
import pytest
from bank_layouts import LAYOUTS, lines_of

from app.statement_generic import read_lines, read_payment
from app.statement_parser import InvalidStatement, Line, parse, pdf_line


def make_pdf(lines):
    from test_bank_statement_uploads import pdf

    return pdf(lines)


def signed(rows):
    return [(r["on_date"], r["amount_cents"] * (1 if r["kind"] == "income" else -1)) for r in rows]


@pytest.mark.parametrize("name", LAYOUTS)
@pytest.mark.parametrize("selected", [True, False])
def test_every_layout(name, selected):
    institution, _, expected, balanced = LAYOUTS[name]
    rows = parse(make_pdf(lines_of(name)), "pdf", institution if selected else None)
    assert signed(rows) == expected
    assert rows.notes.get("balanced") == (1 if balanced else None)
    assert "totals_mismatch" not in rows.notes and "unread_lines" not in rows.notes
    assert "Fulano" not in str(rows) and "FULANO" not in str(rows)


@pytest.mark.parametrize("name", [n for n, item in LAYOUTS.items() if item[3]])
def test_a_missing_movement_is_always_noticed(name):
    """Removing any movement must never leave the file marked as proven."""
    lines, noticed = [pdf_line(line) for line in lines_of(name)], 0
    total = read_lines(lines)
    for row in total:
        rest = [line for number, line in enumerate(lines) if number != row["line"]]
        try:
            notes = read_lines(rest).notes
        except InvalidStatement:
            noticed += 1
            continue
        kept = notes.get("balanced") == 1 and "unread_lines" not in notes
        noticed += not kept
    # The first and the last rows may sit outside the balances that some files print.
    assert noticed >= len(total) - 2


def test_currency_with_decimal_point_only_when_unambiguous():
    assert pdf_line("  -R$ 1,078.68") == "-R$ 1.078,68" and pdf_line("  x").indent == 2
    assert pdf_line("R$ 1.078,68") == "R$ 1.078,68"
    assert pdf_line("PIX 56.37% 12.34") == "PIX 56.37% 12.34"
    assert isinstance(pdf_line("a"), Line)


def test_missing_sign_against_the_words_asks_the_user():
    rows = read_lines(["01/11/2026 COMPRA LOJA -10,00", "02/11/2026 PIX RECEBIDO 20,00", "03/11/2026 COMPRA LOJA 30,00"])
    assert signed(rows) == [("2026-11-01", -1000), ("2026-11-02", 2000)]
    assert rows.notes["unread_lines"] == 1


def test_fees_with_date_are_not_dropped():
    rows = read_lines(["01/11/2026 TAXA MENSAL -10,00", "02/11/2026 LIMITE CONTRATADO TARIFA -5,00"])
    assert signed(rows) == [("2026-11-01", -1000), ("2026-11-02", -500)]


@pytest.mark.parametrize("lines,expected,merchant", [
    (["Comprovante de transferência", "Data de pagamento:", "19/12/2025 - 19:44:36", "Valor:", "R$ 350,00", "Tipo:", "Pix",
      "Favorecido", "Nome:", "PADARIA MODELO LTDA", "CPF/CNPJ:"], ("2025-12-19", -35000), "PADARIA MODELO LTDA"),
    (["Pix enviado", "R$ 1.920,00", "Sobre a transação", "Data do pagamento      Segunda, 16/09/2025", "Horário    13h14",
      "Quem recebeu", "Nome      Fulano de Tal"], ("2025-09-16", -192000), None),
    (["Comprovante de pagamento de boleto", "Data de vencimento:", "15/10/2025", "Valor do boleto (R$);", "51,75",
      "(=) Valor do pagamento (R$):", "51,75", "(=) Data de pagamento:", "10/10/2025"], ("2025-10-10", -5175), None),
    (["Pix recebido", "R$ 80,00", "Data da transação 02/10/2025"], ("2025-10-02", 8000), None),
])
def test_payment_receipts(lines, expected, merchant):
    rows = parse(make_pdf(lines), "pdf")
    assert signed(rows) == [expected]
    assert rows[0].get("context", {}).get("merchant") == merchant and "Fulano" not in str(rows)


@pytest.mark.parametrize("lines", [
    ["Comprovante", "Data do pagamento 01/10/2025", "Valor 10,00", "Valor 20,00"],
    ["Comprovante", "Valor 10,00"],
    ["Contrato qualquer", "Data do pagamento 01/10/2025", "Valor 10,00"],
])
def test_doubtful_receipts_are_refused(lines):
    with pytest.raises(InvalidStatement):
        read_payment([pdf_line(line) for line in lines])


@pytest.mark.parametrize("bank,content,expected,merchants", [
    ("INTER", "Extrato Conta Corrente\nConta ;1\nPeríodo ;01/11/2025 a 30/11/2025\nSaldo ;70,00\n\n"
              "Data Lançamento;Histórico;Descrição;Valor;Saldo\n14/11/2025;Pix enviado;Fulano de Tal;-20,00;70,00\n"
              "13/11/2025;Compra no debito;Padaria Modelo;-10,00;90,00\n",
     [("2025-11-14", -2000), ("2025-11-13", -1000)], [None, "Padaria Modelo"]),
    ("INTER", "Data;Lançamento;Categoria;Tipo;Valor\n13/11/2025;PADARIA MODELO;RESTAURANTES;Compra à vista;R$ 1.010,00\n",
     [("2025-11-13", -101000)], ["PADARIA MODELO"]),
    ("C6", "Data de Compra;Nome no Cartão;Final do Cartão;Categoria;Descrição;Parcela;Valor (em US$);Cotação (em R$);Valor (em R$)\n"
           "13/11/2025;FULANO DE TAL;1234;Alimentação;PADARIA MODELO;Única;0;0;10.50\n",
     [("2025-11-13", -1050)], ["PADARIA MODELO"]),
    (None, "Data;Tipo;Descrição;Valor\n13/11/2025;Débito;Compra no débito - Padaria Modelo;10,00\n",
     [("2025-11-13", -1000)], ["Padaria Modelo"]),
])
def test_csv_of_smaller_banks(bank, content, expected, merchants):
    rows = parse(content.encode(), "csv", bank)
    assert signed(rows) == expected
    assert [r.get("context", {}).get("merchant") for r in rows] == merchants
    assert "ulano" not in str(rows)
    assert rows.notes.get("balanced") == (1 if "Saldo\n" in content else None)


def test_wrong_balance_column_is_not_a_proof():
    content = "Data;Descrição;Valor;Saldo\n13/11/2025;A;-10,00;90,00\n14/11/2025;B;-20,00;71,00\n"
    assert "balanced" not in parse(content.encode(), "csv").notes
