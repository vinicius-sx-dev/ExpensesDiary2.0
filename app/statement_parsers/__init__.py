"""Institution strategies; format readers keep their security checks in statement_parser.

Profiles describe accepted columns, not a promise to support every export of a bank.
PicPay and Banco do Brasil were checked with real files; the structure of 14 banks was
rebuilt from published samples in tests/bank_layouts.py. See docs/STATEMENT_IMPORTS.md.
"""

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__ == "app.statement_parsers":
    from .. import statement_parser as core
    from ..merchant_text import COMPANY, is_owner, known, merchant_from
else:  # Standalone restricted worker; never import application settings/secrets.
    import statement_parser as core
    from merchant_text import COMPANY, is_owner, known, merchant_from


class BankStatementError(core.InvalidStatement):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def fail(code="unsupported_layout"):
    raise BankStatementError(code)


def safe_merchant(value):
    """Keep explicit purchase merchants only, without documents, links or control text."""
    value = re.sub(
        r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b|\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b", "", value
    )
    value = " ".join(value.split()).strip(" -/")
    if not value:
        return ""
    if len(value) > 120 or re.search(
        r"[<>\x00-\x1f\x7f]|https?://|[\u202a-\u202e\u2066-\u2069]", value, re.I
    ):
        fail()
    return value


def check_issuer(text, institution):
    """Use issuer metadata, never bank names in merchant/transfer descriptions."""
    found = set()
    for line in text.splitlines():
        n = core.norm(line)
        for key, profile in REGISTRY.items():
            # Exact issuer line, a labeled bank, or the known PicPay legal footer.
            if any(
                n == name
                or re.match(r"^(?:banco|instituicao)\s*[:;=]\s*" + re.escape(name) + r"$", n)
                for name in profile.names
            ):
                found.add(key)
        if "picpay servicos s/a" in n:
            found.add("PICPAY")
    # OFX bank identifier is metadata; no guessing from MEMO/NAME.
    ids = re.findall(r"<BANKID>\s*(\d{1,8})\s*(?:<|$)", text, re.I)
    for identifier in ids:
        for key, profile in REGISTRY.items():
            if identifier.lstrip("0") in {i.lstrip("0") for i in profile.bank_ids}:
                found.add(key)
    if found and institution not in found:
        fail("institution_mismatch")


@dataclass(frozen=True)
class BankStrategy:
    names: tuple[str, ...]
    bank_ids: tuple[str, ...]
    columns: dict[str, str] = field(default_factory=dict)

    @property
    def aliases(self):
        return {**core.ALIASES, **self.columns}

    def table(self, rows):
        # Find the header after a bounded issuer/account preamble.
        start = next(
            (
                i
                for i, row in enumerate(rows[:30])
                if "date" in [core.column(c, self.aliases) for c in row]
                and any(core.column(c, self.aliases) in {"amount", "credit"} for c in row)
            ),
            None,
        )
        if start is None:
            fail()
        rows = rows[start:]
        header = rows[0]
        clean = [header]
        for row in rows[1:]:
            if not any(c.strip() for c in row) or row == header:
                continue
            # Only explicit standalone summaries; never discard a dated transaction.
            if re.fullmatch(
                r"(?:saldo anterior|saldo final|total de entradas|total de saidas)",
                core.norm(row[0]),
            ):
                continue
            clean.append(row)
        return core.table(clean, self.aliases)

    def csv(self, data):
        s = core.text(data)
        # Sniff header + data instead of unrelated preamble lines.
        for delimiter in (";", ",", "\t"):
            try:
                rows = list(csv.reader(io.StringIO(s), delimiter=delimiter, strict=True))
                if any("date" in [core.column(c, self.aliases) for c in r] for r in rows[:30]):
                    return self.table(rows)
            except csv.Error:
                continue
        fail()

    def pdf(self, lines):
        return self.table(core.layout_rows(lines, self.aliases))


def city_suffix(merchants):
    """Card terminals append "city + Bra". The city is the ending shared by most shops."""
    names = {tuple(m.split()) for m in merchants if m.casefold().endswith(" bra")}
    endings: dict = defaultdict(int)
    for name in names:
        for size in (2, 3, 4):
            if len(name) > size:
                endings[tuple(w.casefold() for w in name[-size:])] += 1
    common = max((e for e, count in endings.items() if count >= 3), key=lambda e: (endings[e], len(e)), default=None)

    def cut(merchant):
        words = merchant.split()
        plain = tuple(w.casefold() for w in words)
        if plain[-1:] != ("bra",):
            city = common[:-1] if common else ()
            return " ".join(words[:-len(city)]) if city and len(words) > len(city) and plain[-len(city):] == city else ""
        size = len(common) if common and tuple(w.casefold() for w in words[-len(common):]) == common else 1
        return " ".join(words[:-size])

    return cut


class PicPayStrategy(BankStrategy):
    HEADER = ["data", "hora", "tipo", "origem / destino", "valor", "forma de pagamento"]
    DEBIT = {
        "compra realizada",
        "pix enviado",
        "pix automatico enviado",
        "dinheiro guardado",
        "guardado no cofrinho",
        "pagamento realizado",
        "boleto pago",
    }
    CREDIT = {
        "pix recebido",
        "dinheiro resgatado",
        "pix devolvido",
        "compra estornada",
        "rendimento",
    }
    MONTHS = {
        m: i + 1
        for i, m in enumerate(
            (
                "janeiro",
                "fevereiro",
                "marco",
                "abril",
                "maio",
                "junho",
                "julho",
                "agosto",
                "setembro",
                "outubro",
                "novembro",
                "dezembro",
            )
        )
    }

    def row(self, d, clock, kind, merchant, raw):
        kind = core.norm(kind)
        # A signed amount is mandatory: descriptive type cannot silently flip it.
        if not re.match(r"^[+\-−]\s*R\$", raw.strip()):
            fail()
        row = core.movement(d, raw)
        # New movement types appear over time; the sign alone still proves their direction.
        if kind != "pix devolvido" and kind in self.DEBIT | self.CREDIT and (row["kind"] == "expense") != (kind in self.DEBIT):
            fail()
        values = {"time": clock}
        merchant = safe_merchant(merchant)
        if kind in {"compra realizada", "compra estornada"}:
            values["merchant"] = merchant
        elif "cofrinho" not in kind and kind not in {"dinheiro guardado", "dinheiro resgatado"}:
            # Payments to shops and organizations are kept; names of people are not.
            values["merchant"] = merchant_from(merchant) or (
                merchant if known(merchant)[1] or COMPANY.search(core.norm(merchant)) else "")
        row["context"] = core.extract_context(values, row["on_date"])
        row["counterpart"] = merchant
        if "cofrinho" in kind or kind in {"dinheiro guardado", "dinheiro resgatado"}:
            row["review_reason"] = "internal_transfer"
        if kind == "compra estornada" or (kind == "pix devolvido" and row["kind"] == "income"):
            row["review_reason"] = "refund"
        return row

    def finish(self, rows, owner="", balances=None):
        """Mark own transfers, drop the repeated city suffix and prove daily balances."""
        owner = owner or core.holder()
        cut = city_suffix([r["context"].get("merchant", "") for r in rows])
        for row in rows:
            counterpart = row.pop("counterpart")
            if not row.get("review_reason") and is_owner(counterpart, owner):
                row["review_reason"] = "internal_transfer"
            merchant = row["context"].get("merchant")
            if merchant and cut(merchant):
                row["context"]["merchant"] = cut(merchant)
        notes = {}
        days = sorted((balances or {}).items())
        if len(days) > 1:
            net = defaultdict(int)
            for row in rows:
                net[row["on_date"]] += row["amount_cents"] * (1 if row["kind"] == "income" else -1)
            proven = all(after - before == net[day] for (_, before), (day, after) in zip(days, days[1:]))
            notes["balanced" if proven else "totals_mismatch"] = 1
        return core.Rows(rows, notes)

    def csv(self, data):
        try:
            rows = list(csv.reader(io.StringIO(core.text(data)), strict=True))
        except csv.Error:
            fail()
        if not rows or [core.norm(c) for c in rows[0]] != self.HEADER:
            return super().csv(data)
        result = []
        for row in rows[1:]:
            if not row:
                continue
            if len(row) != 6 or any(len(c) > 1000 for c in row):
                fail()
            d, clock, kind, merchant, raw, _payment = row
            result.append(self.row(d, clock, kind, merchant, raw))
        return self.finish(result)

    def pdf(self, lines):
        if not any("origem / destino" in core.norm(line) for line in lines):
            return super().pdf(lines)
        result, current_date, header, continuation, footer = [], None, False, False, False
        prefix, balances = "", {}
        for line in lines:
            n = core.norm(line)
            match = re.match(r"^(\d{1,2}) de ([a-z]+) (?:de )?(\d{4})\s+saldo ao final do dia:", n)
            if match:
                month = self.MONTHS.get(match[2])
                if not month:
                    fail()
                current_date = f"{match[3]}-{month:02d}-{int(match[1]):02d}"
                closing = re.search(r"([-−]?)\s*R\$\s*([-−]?)([\d.]+,\d{2})\s*$", line)
                if closing:
                    value = int(re.sub(r"\D", "", closing[3]))
                    balances[current_date] = -value if closing[1] or closing[2] else value
                header, continuation, footer = False, False, False
                continue
            if n.startswith("hora") and "origem / destino" in n and "valor" in n:
                header, continuation, footer = True, False, False
                continue
            if n.startswith("documento emitido em:"):
                footer, continuation = True, False
                continue
            if re.match(r"^\d{2}:\d{2}\s", line):
                if not current_date or not header or footer:
                    fail()
                cols = re.split(r"\s{2,}", line)
                if len(cols) not in (4, 5):
                    fail()
                clock, kind, merchant = cols[:3]
                result.append(
                    self.row(current_date, clock, kind, (prefix + " " + merchant).strip(), cols[-1])
                )
                prefix = ""
                continuation = True
                continue
            if header and not footer:
                # Wrapped merchant cell. Never treat an unrecognized monetary row as text.
                if re.search(r"^[+\-−]\s*R\$|R\$\s*\d", line) or len(re.split(r"\s{2,}", line)) != 1:
                    fail()
                if not continuation:
                    prefix = safe_merchant((prefix + " " + line).strip())
                    continue
                wrapped = safe_merchant(result[-1]["counterpart"] + " " + line)
                result[-1]["counterpart"] = wrapped
                if result[-1]["context"].get("merchant", "") and wrapped.startswith(result[-1]["context"]["merchant"]):
                    result[-1]["context"]["merchant"] = wrapped
        if prefix:
            fail()
        return self.finish(result, re.sub(r"[^A-Za-zÀ-ÿ ]", "", lines[0]) if lines else "", balances)


REGISTRY = {
    "PICPAY": PicPayStrategy(("picpay",), ("380",)),
    "NUBANK": BankStrategy(("nubank", "nu pagamentos"), ("260",)),
    "BANCO_DO_BRASIL": BankStrategy(
        ("banco do brasil", "bb"),
        ("001",),
        {"data movimento": "date", "lote": "ignored", "valor r$": "amount"},
    ),
    "ITAU": BankStrategy(
        ("itau", "itau unibanco"),
        ("341",),
        {"valor (r$)": "amount", "saldo (r$)": "balance", "ag./origem": "ignored"},
    ),
    "BRADESCO": BankStrategy(
        ("bradesco", "banco bradesco"),
        ("237",),
        {
            "credito (r$)": "credit",
            "debito (r$)": "debit",
            "saldo (r$)": "balance",
            "docto.": "ignored",
        },
    ),
    "SANTANDER": BankStrategy(
        ("santander", "banco santander"),
        ("033",),
        {
            "data de movimentacao": "date",
            "descricao do lancamento": "description",
            "valor (r$)": "amount",
        },
    ),
    "CAIXA": BankStrategy(
        ("caixa", "caixa economica federal"),
        ("104",),
        {"data mov.": "date", "nr. doc.": "ignored", "valor (r$)": "amount"},
    ),
    "BTG": BankStrategy(
        ("btg", "btg pactual", "banco btg pactual"),
        ("208",),
        {
            "data de liquidacao": "date",
            "descricao do movimento": "description",
            "valor (r$)": "amount",
        },
    ),
    "SICREDI": BankStrategy(
        ("sicredi", "banco sicredi"),
        ("748",),
        {"data lanc.": "date", "num. documento": "ignored", "valor (r$)": "amount"},
    ),
    # Smaller banks and fintechs. Their PDF tables go to the reader by content.
    "INTER": BankStrategy(
        ("banco inter", "inter", "banco inter s.a."), ("077",)),
    "C6": BankStrategy(
        ("c6 bank", "banco c6 s.a.", "banco c6"), ("336",),
        {"valor (em us$)": "ignored"}),
    "PAGBANK": BankStrategy(("pagbank", "pagseguro", "pagseguro internet s.a."), ("290",)),
    "NEON": BankStrategy(("neon", "banco neon", "neon pagamentos"), ("735", "536")),
    "NEXT": BankStrategy(("banco next", "next"), ("237",)),
    "WILL": BankStrategy(("will bank", "willbank"), ("280",)),
    "PAN": BankStrategy(
        ("banco pan", "banco pan s/a"), ("623",), {"data de lancto": "date"}),
    "ORIGINAL": BankStrategy(("banco original",), ("212",)),
    "SAFRA": BankStrategy(("banco safra", "safra"), ("422",)),
    "BMG": BankStrategy(("banco bmg", "bmg"), ("318",)),
    "SICOOB": BankStrategy(("sicoob", "sicoob - sistema de cooperativas de credito do brasil"), ("756",)),
    "BANRISUL": BankStrategy(("banrisul", "b a n r i s u l"), ("041",)),
    "BRB": BankStrategy(("brb", "banco de brasilia"), ("070",)),
    "BANCO_DO_NORDESTE": BankStrategy(("banco do nordeste",), ("004",)),
    "STONE": BankStrategy(("stone", "stone instituicao de pagamento s.a."), ("197",)),
    "INFINITEPAY": BankStrategy(("infinitepay",), ("542",)),
    "CORA": BankStrategy(("cora", "cora scfi"), ("403",)),
    "MERCADO_PAGO": BankStrategy(
        ("mercado pago",),
        ("323",),
        {
            "date": "date",
            "transaction_type": "description",
            "transaction_net_amount": "amount",
            "reference_id": "ignored",
            "transaction_amount": "amount",
            "balance": "balance",
        },
    ),
}


def parse_bank(data, fmt, institution):
    strategy = REGISTRY.get(institution)
    if strategy is None:
        fail("invalid_institution")
    if fmt == "pdf":
        lines = core.pdf_lines(data)
        metadata = []
        for line in lines:
            if "picpay servicos s/a" in core.norm(line):
                metadata.append("PicPay")
            if "origem / destino" in core.norm(line) and institution != "PICPAY":
                fail("institution_mismatch")
        for line in lines:
            if re.match(r"(?i)^(data|date|hora)\b", line):
                break
            metadata.append(line)
        check_issuer("\n".join(metadata), institution)
        return strategy.pdf(lines)
    if fmt == "docx":
        rows, metadata = core.docx_table(data, with_metadata=True)
        check_issuer(
            metadata + "\n" + "\n".join(row[0] for row in rows if len(row) == 1), institution
        )
        return strategy.table(rows)
    s = core.text(data)
    if fmt == "csv":
        # Inspect only preamble, not transaction cells.
        preamble = []
        for line in s.splitlines()[:30]:
            if any(word in core.norm(line) for word in ("data", "date")) and any(
                sep in line for sep in (",", ";", "\t")
            ):
                break
            preamble.append(line)
        check_issuer("\n".join(preamble), institution)
        first = next(csv.reader(io.StringIO(s)), [])
        if [core.norm(c) for c in first] == PicPayStrategy.HEADER and institution != "PICPAY":
            fail("institution_mismatch")
        return strategy.csv(data)
    check_issuer(s, institution)
    return {"ofx": core.ofx_rows, "xml": core.xml_rows}[fmt](data)
