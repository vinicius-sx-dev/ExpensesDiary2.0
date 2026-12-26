"""Random documents must be read, questioned or refused, never crash or invent money."""
import random
import re

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.merchant_text import redact
from app.statement_ai import grounded, reconcile
from app.statement_generic import is_card_bill, line_amounts, read_lines
from app.statement_parser import InvalidStatement, parse

PIECES = st.sampled_from([
    "01/11/2026", "02/11", "03 NOV 2026", "31/02/2026", "10,00", "-5,00", "1.234,56 C", "7,00-", "8,00 (+)", "R$ 9,99", "− R$ 3,10",
    "SALDO DO DIA", "Saldo Anterior", "Total de saídas", "Total de entradas", "Compra no débito", "PIX ENVIADO", "Pix recebido",
    "FULANO DE TAL", "LOJA LTDA", "fatura", "vencimento", "12:30", "PARC 02/10", "S A L D O", "\u202e", "<script>", "0,00", "99999999999,99", "",
])
LINES = st.lists(st.lists(PIECES, max_size=6).map("  ".join), max_size=25)


@settings(max_examples=1500, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(LINES)
def test_generic_reader_only_returns_written_amounts(lines):
    try:
        rows = read_lines(lines)
    except InvalidStatement:
        return
    clean = [line.strip() for line in lines if line.strip()]
    for row in rows:
        assert row["amount_cents"] in line_amounts(clean[row["line"]])
        assert row["kind"] in {"income", "expense"} and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["on_date"])
        assert "<" not in str(row)
        assert row["amount_cents"] <= 10_000_000_000
        source = " ".join(clean)
        if not is_card_bill(clean) and "Compra" not in source and "LTDA" not in source:
            assert "FULANO" not in str(row)  # In a bill or purchase, this position is a shop.
    questions = reconcile([dict(r) for r in rows], [redact(x) for x in clean], rows.notes, [])[1]
    assert len({q["id"] for q in questions}) == len(questions)


@settings(max_examples=600, deadline=None)
@given(st.text(max_size=300), st.sampled_from(["csv", "txt", "ofx", "xml", "pdf", "docx", "xlsx"]))
def test_any_file_is_refused_cleanly(content, fmt):
    try:
        parse(content.encode(), fmt)
    except Exception as exc:
        assert isinstance(exc, (InvalidStatement, ValueError, SyntaxError)) or fmt in {"pdf", "docx", "xlsx"}, repr(exc)


JSON = st.recursive(st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20),
                    lambda c: st.lists(c, max_size=3) | st.dictionaries(st.text(max_size=10), c, max_size=3), max_leaves=6)


@settings(max_examples=800, deadline=None)
@given(st.fixed_dictionaries({k: JSON for k in ("line", "on_date", "amount", "direction", "confidence", "category")}))
def test_untrusted_ai_answers_never_crash(item):
    assert grounded(item, ["01/11/2026 COMPRA 10,00"], {0}) is None or item["line"] == 0


@settings(max_examples=500, deadline=None)
@given(st.lists(st.sampled_from("abcdefghij"), min_size=4, max_size=9).map("".join), st.integers(10**10, 10**11 - 1))
def test_unknown_names_and_long_numbers_never_leave(name, number):
    secret = "Zq" + name
    line = f"01/11/2026 Pix enviado {secret} {number} {str(number)[:3]}.{str(number)[3:6]}.{str(number)[6:9]}-{str(number)[9:]} -10,00"
    result = redact(line)
    assert secret not in result and str(number) not in result


def test_balance_property_with_hidden_directions():
    rng = random.Random(7)
    for _ in range(200):
        balance, lines = 100_000, ["01/11/2026 SALDO ANTERIOR 1.000,00"]
        truth = []
        for _ in range(rng.randint(1, 12)):
            value, sign = rng.randint(1, 50_000), rng.choice((1, -1))
            balance += sign * value
            truth.append((value, "income" if sign > 0 else "expense"))
            text = f"{abs(balance) // 100:,}".replace(",", ".") + f",{abs(balance) % 100:02d}" + ("-" if balance < 0 else "")
            lines.append(f"02/11/2026 LANCAMENTO XPTO {value // 100},{value % 100:02d} {text}")
        rows = read_lines(lines)
        assert [(r["amount_cents"], r["kind"]) for r in rows] == truth
        assert rows.notes.get("balanced") == 1 and "unread_lines" not in rows.notes
