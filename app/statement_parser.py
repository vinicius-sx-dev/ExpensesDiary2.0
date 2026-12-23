"""Data-only parsers. Run through statement_worker, never in the API process."""

import csv
import hashlib
import io
import json
import os
import re
import unicodedata
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from defusedxml import ElementTree as ET

if TYPE_CHECKING or __package__:
    from .merchant_text import SWEEP, merchant_from, reason_for, redact
else:
    from merchant_text import SWEEP, merchant_from, reason_for, redact

MAX_BYTES = 5 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024
MAX_ROWS = 2000


class InvalidStatement(ValueError):
    pass


class MissingTextLayer(InvalidStatement):
    code = "missing_text_layer"


class Rows(list):
    """Movements plus non-sensitive reading notes, such as the number of unread lines."""

    def __init__(self, rows=(), notes=None):
        super().__init__(rows)
        self.notes = notes or {}


def reject():
    raise InvalidStatement("Extrato inválido, ambíguo ou não suportado. Exporte em CSV ou OFX.")


def norm(s):
    return "".join(
        c for c in unicodedata.normalize("NFKD", s.strip().lower()) if not unicodedata.combining(c)
    )


def text(data):
    if b"\x00" in data:
        reject()
    try:
        s = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = data.decode("cp1252")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    if len(s) > MAX_TEXT or any(ord(c) < 32 and c not in "\r\n\t" for c in s):
        reject()
    if re.search(r"<\s*(?:script|html|iframe)|<!\s*(?:DOCTYPE|ENTITY)", s, re.I):
        reject()
    return s


def day(s):
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            d = datetime.strptime(s.strip(), fmt).date()
            if date(2000, 1, 1) <= d <= datetime.now(ZoneInfo("America/Sao_Paulo")).date():
                return d.isoformat()
        except ValueError:
            pass
    reject()


def money(s, decimal_comma):
    raw = s.strip().replace("−", "-")
    token = re.fullmatch(r"([+-]?)\s*(?:R\$\s*)?([+-]?)([0-9][0-9.,]*)", raw)
    if not token or (token[1] and token[2]):
        reject()
    s = (token[1] or token[2]) + token[3]
    # Do not guess ambiguous thousands/decimal separators.
    pattern = (
        r"[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{2})?" if decimal_comma else r"[+-]?\d+(?:\.\d{2})?"
    )
    if not re.fullmatch(pattern, s):
        reject()
    n = Decimal(s.replace(".", "").replace(",", ".") if decimal_comma else s) * 100
    if not n or abs(n) > 10_000_000_000:
        reject()
    return int(n)


CREDIT_WORDS = {"c", "credito", "credit", "entrada", "income", "receita"}
DEBIT_WORDS = {"d", "debito", "debit", "saida", "expense", "despesa"}


def movement(d, value, direction="", decimal_comma=True):
    sign = norm(direction)
    credit, debit = CREDIT_WORDS, DEBIT_WORDS
    n = money(value, decimal_comma)
    if sign:
        if sign not in credit | debit or (n < 0 and sign in credit):
            reject()
        n = abs(n) * (-1 if sign in debit else 1)
    return {"on_date": day(d), "amount_cents": abs(n), "kind": "income" if n > 0 else "expense"}


SUMMARY_ROW = re.compile(
    r"^(?:s ?a ?l ?d ?o|sdo|balance)\b|^total (?:de |das |dos |do )?(?:entradas|saidas|creditos|debitos|periodo|geral)\b|^total$"
)

ALIASES = {
    "title": "description",
    "estabelecimento": "merchant",
    "merchant": "merchant",
    "endereco": "address",
    "address": "address",
    "horario": "time",
    "hora": "time",
    "time": "time",
    "data": "date",
    "date": "date",
    "data lancamento": "date",
    "data de lancamento": "date",
    "valor": "amount",
    "amount": "amount",
    "valor lancamento": "amount",
    "tipo": "direction",
    "natureza": "direction",
    "c/d": "direction",
    "d/c": "direction",
    "entrada": "credit",
    "credito": "credit",
    "credit": "credit",
    "saida": "debit",
    "debito": "debit",
    "debit": "debit",
    "descricao": "description",
    "historico": "description",
    "description": "description",
    "lancamento": "description",
    "lancamentos": "description",
    "titulo": "description",
    "movimentacao": "description",
    "tipo de transacao": "description",
    "detalhe": "description",
    "data da compra": "date",
    "data de compra": "date",
    "data contabil": "ignored",
    "entradas": "credit",
    "creditos": "credit",
    "saidas": "debit",
    "debitos": "debit",
    "saldo do dia": "balance",
    "saldo": "balance",
    "balance": "balance",
    "documento": "ignored",
    "identificador": "ignored",
    "id": "ignored",
    "cpf": "ignored",
    "cnpj": "ignored",
    "conta": "ignored",
    "agencia": "ignored",
}


def column(name, aliases):
    """Role of a column. "Valor (R$)" and "Entrada(R$)" are the plain names plus the currency."""
    name = norm(name)
    return aliases.get(name) or aliases.get(re.sub(r"\s*\(?(?:em )?r\$\)?$", "", name))


def table(rows, aliases=None, *, explicit_direction=False):
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not 2 <= len(rows) <= MAX_ROWS + 1 or len(rows[0]) > 20:
        reject()
    names = [norm(c) for c in rows[0]]
    headers = [column(name, aliases or ALIASES) for name in names]
    if headers.count("date") != 1:
        reject()
    # Card CSV files print purchases as positive amounts: Nubank, Inter and C6.
    card = ({"date", "title", "amount"}.issubset(names) or {"data", "lancamento", "categoria", "tipo", "valor"}.issubset(names)
            or "final do cartao" in names)
    for place, role in enumerate(headers):
        # "Tipo" may hold credit/debit or only the kind of operation.
        if role == "direction" and any(
                norm(r[place]) not in CREDIT_WORDS | DEBIT_WORDS | {""} for r in rows[1:] if len(r) > place):
            headers[place] = "description"
    notes = {}
    if None in headers:
        if len([h for h in headers if h]) < 2:
            reject()
        headers = [h or "ignored" for h in headers]
        notes["ignored_columns"] = headers.count("ignored")
    for k in (
        "amount",
        "direction",
        "credit",
        "debit",
        "balance",
        "merchant",
        "address",
        "time",
    ):
        if headers.count(k) > 1:
            reject()
    if set(headers).intersection({"amount", "credit", "debit"}) not in ({"amount"}, {"credit", "debit"}):
        reject()
    result = []
    states: list = []
    for r in rows[1:]:
        if len(r) != len(headers) or any(len(c) > 1000 for c in r):
            reject()
        v = dict(zip(headers, r))
        words = [cell.strip() for name, cell in zip(headers, r) if name == "description" and cell.strip()]
        v["description"] = " - ".join(dict.fromkeys(words))  # Histórico + Descrição.
        # A balance row must not become income/expense, even if it has a date.
        if SUMMARY_ROW.match(norm(v.get("description", ""))):
            notes["summary_rows"] = notes.get("summary_rows", 0) + 1
            continue
        if "amount" in v:
            raw = v["amount"].strip()
            suffix = re.search(r"\s*([CD])$", raw, re.I)
            direction = v.get("direction", "")
            if suffix:
                if direction and norm(direction) != norm(suffix[1]):
                    reject()
                direction, raw = suffix[1], raw[: suffix.start()]
            if explicit_direction and not direction.strip() and not raw.startswith(("+", "-", "−")):
                reject()
            # Decimal style is explicit per cell (both styles accepted, no 1.234 guessing).
            comma = "," in raw or "." not in raw
            if card and not direction:
                if raw.startswith(("-", "−")):
                    direction, raw = "c", raw[1:]
                else:
                    direction = "d"
            result.append(movement(v["date"], raw, direction, comma))
        else:
            credit, debit = v["credit"].strip(), v["debit"].strip()
            zeros = {"", "0", "0,00", "0.00", "-"}
            if (credit in zeros) == (debit in zeros):
                reject()
            raw, direction = (debit, "d") if credit in zeros else (credit, "c")
            if raw.startswith("-"):
                reject()
            result.append(movement(v["date"], raw, direction, "," in raw or "." not in raw))
        states.append((result[-1]["amount_cents"] * (1 if result[-1]["kind"] == "income" else -1), v.get("balance", "")))
        description = norm(v.get("description", ""))
        if description in {"pagamento de fatura", "pagamento de fatura de cartao", "pagamento da fatura"}:
            result[-1]["review_reason"] = "card_payment"
        elif card and result[-1]["kind"] == "income" and description.startswith("pagamento"):
            result[-1]["review_reason"] = "card_payment"
        elif description in {"transferencia entre contas proprias", "transferencia entre minhas contas"}:
            result[-1]["review_reason"] = "internal_transfer"
        elif description in {"estorno de compra", "reembolso de compra"} and result[-1]["kind"] == "income":
            result[-1]["review_reason"] = "refund"
        if not v.get("merchant", "").strip():
            purchase = card and result[-1]["kind"] == "expense"
            # Each cell alone first; then "Compra no débito" + "Loja" written in two columns.
            v["merchant"] = next((m for text in [*words, v["description"]] if (m := merchant_from(text, card=purchase))), "")
        context = extract_context(v, result[-1]["on_date"])
        if context:
            result[-1]["context"] = context
        if not result[-1].get("review_reason") and not card:
            reason = reason_for(v.get("description", ""), holder())
            if reason:
                result[-1]["review_reason"] = reason
        if SWEEP.search(description):
            result.pop()
            notes["sweep_rows"] = notes.get("sweep_rows", 0) + 1
    if not result:
        reject()
    if ("amount" in headers and "direction" not in headers and not card
            and all(row["kind"] == "income" for row in result)
            and not any("+" in cell for row in rows[1:] for cell in row)):
        notes["direction_assumed"] = 1
    if running_balance(states):
        notes["balanced"] = 1
        notes.pop("direction_assumed", None)
    return Rows(result, notes)


def running_balance(states):
    """True only when the balance column explains every movement, in either order."""
    def value(cell):
        raw = re.sub(r"^\s*(-?)\s*R\$\s*", r"\1", cell.replace("−", "-")).strip()
        if re.fullmatch(r"-?0+(?:[.,]0{2})?", raw):
            return 0
        return money(raw, "," in raw or "." not in raw)

    try:
        known = [(amount, value(cell)) for amount, cell in states]
    except InvalidStatement:
        return False
    pairs = list(zip(known, known[1:]))
    return bool(pairs) and (all(b[1] - a[1] == b[0] for a, b in pairs) or all(a[1] - b[1] == a[0] for a, b in pairs))


def extract_context(values, on_date):
    # Only explicit columns. Free-form bank descriptions may contain counterparty PII.
    context = {}
    for key, maximum in (("merchant", 120), ("address", 200)):
        value = values.get(key, "").strip()
        if value:
            if len(value) > maximum or re.search(
                r"[<>\x00-\x1f]|https?://|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b|\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b",
                value,
                re.I,
            ):
                reject()
            context[key] = value
    clock = values.get("time", "").strip()
    if clock:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock):
            reject()
        timestamp = datetime.fromisoformat(on_date + "T" + clock).replace(
            tzinfo=ZoneInfo("America/Sao_Paulo")
        )
        if timestamp > datetime.now(timestamp.tzinfo):
            reject()
        context["occurred_at"] = timestamp.isoformat()
    return context


def csv_rows(data):
    s = text(data)
    try:
        dialect = csv.Sniffer().sniff(s[:8192], delimiters=";,\t")
        return table(list(csv.reader(io.StringIO(s), dialect, strict=True)))
    except csv.Error:
        reject()


def xml_rows(data):
    # Only explicit statement schemas, never arbitrary XML documents or invoices.
    root = ET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if re.fullmatch(r"\{urn:iso:std:iso:20022:tech:xsd:camt\.053\.001\.\d{2}\}Document", root.tag):
        namespace = root.tag.split("}")[0] + "}"
        rows = []
        for entry in root.iter(namespace + "Ntry"):
            amount = entry.find(namespace + "Amt")
            indicator = entry.findtext(namespace + "CdtDbtInd", "")
            status = entry.find(namespace + "Sts")
            if (
                amount is None
                or amount.attrib.get("Ccy") != "BRL"
                or indicator not in {"CRDT", "DBIT"}
            ):
                reject()
            if (
                status is None
                or (status.text or "").strip() != "BOOK"
                and status.findtext(namespace + "Cd") != "BOOK"
            ):
                reject()
            book = entry.find(namespace + "BookgDt")
            if book is None:
                reject()
            d = book.findtext(namespace + "Dt", "")
            if not d:  # Do not silently truncate timestamps/time zones.
                reject()
            raw = amount.text or ""
            if raw.startswith("-"):
                reject()
            rows.append(movement(d, raw, "c" if indicator == "CRDT" else "d", False))
        return rows
    if root.tag not in {"extrato", "statement", "OFX", "Document"}:
        reject()
    if root.tag == "OFX":
        currencies = [e.text for e in root.iter("CURDEF")]
        if not currencies or any(c != "BRL" for c in currencies):
            reject()
        scopes = {}
        for statement in root.iter("STMTRS"):
            scope = [statement.findtext("BANKACCTFROM/" + field, "").strip() for field in ("BANKID", "ACCTID", "ACCTTYPE")]
            if all(scope[:2]) and all(len(x) <= 128 for x in scope):
                for tr in statement.findall("BANKTRANLIST/STMTTRN"):
                    scopes[tr] = scope
        seen = set()
        rows = []
        for tr in root.iter("STMTTRN"):
            if any(len(tr.findall(k)) > 1 for k in ("DTPOSTED", "TRNAMT", "FITID")):
                reject()
            d, amount = tr.findtext("DTPOSTED", ""), tr.findtext("TRNAMT", "")
            if not re.fullmatch(r"\d{8}(?:\d{6}(?:\.\d+)?(?:\[[^\]]{1,30}\])?)?", d):
                reject()
            rows.append(movement(f"{d[:4]}-{d[4:6]}-{d[6:8]}", amount, decimal_comma=False))
            merchant = merchant_from(tr.findtext("NAME") or tr.findtext("MEMO", ""))
            if merchant:
                rows[-1]["context"] = {"merchant": merchant}
            fitid = tr.findtext("FITID", "").strip()
            if tr in scopes and fitid:
                if len(fitid) > 256:
                    reject()
                material = json.dumps(["OFX-BRL", *scopes[tr], fitid], separators=(",", ":")).encode()
                identity = hashlib.sha256(material).hexdigest()
                if identity in seen:
                    reject()
                seen.add(identity)
                rows[-1]["source_identity"] = identity
        return rows
    if root.tag == "Document":
        reject()  # Namespaced ISO 20022 is handled below.
    if root.attrib.get("currency", root.attrib.get("moeda", "BRL")) != "BRL":
        reject()
    rows = []
    for tr in root:
        if tr.tag not in {"movimentacao", "transaction"}:
            reject()
        keys = [e.tag for e in tr]
        if len(set(keys)) != len(keys) or set(keys) - {
            "data",
            "date",
            "valor",
            "amount",
            "tipo",
            "direction",
            "descricao",
            "description",
        }:
            reject()
        for left, right in (("data", "date"), ("valor", "amount"), ("tipo", "direction"), ("descricao", "description")):
            if left in keys and right in keys:
                reject()
        if re.search(r"\b(saldo|total|balance)\b", norm(tr.findtext("descricao") or tr.findtext("description", ""))):
            reject()
        d = tr.findtext("data") or tr.findtext("date", "")
        a = tr.findtext("valor") or tr.findtext("amount", "")
        rows.append(
            movement(
                d, a, tr.findtext("tipo") or tr.findtext("direction", ""), "," in a or "." not in a
            )
        )
    return rows


def ofx_rows(data):
    s = text(data)
    start = s.find("<OFX>")
    if start < 0 or len(s[:start]) > 1024:
        reject()
    body = s[start:]
    if "</TRNAMT>" not in body:  # OFX 1.x SGML: close only known leaf elements.
        body = re.sub(
            r"<([A-Z0-9.]+)>([^<]+)",
            lambda m: f"<{m[1]}>{m[2].strip()}</{m[1]}>" if m[2].strip() else m[0],
            body,
        )
    return xml_rows(body.encode())


def office_xml(data):
    if not data.startswith(b"PK\x03\x04"):
        reject()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if (len(entries) > 150 or len(entries) != len(names)
                or "[Content_Types].xml" not in names
                or sum(entry.file_size for entry in entries) > 10 * 1024 * 1024):
            reject()
        documents = {}
        for entry in entries:
            name = entry.filename
            if (entry.flag_bits & 1 or entry.file_size > MAX_TEXT
                    or entry.file_size > max(entry.compress_size, 1) * 100
                    or ".." in name or name.startswith("/") or "\\" in name
                    or not name.endswith((".xml", ".rels"))):
                reject()
            root = ET.fromstring(archive.read(entry), forbid_dtd=True,
                                 forbid_entities=True, forbid_external=True)
            for node in root.iter():
                attrs = str(node.attrib).lower()
                if node.attrib.get("TargetMode", "").lower() == "external" or any(
                    token in attrs for token in ("macroenabled", "vbaproject", "oleobject")
                ):
                    reject()
            documents[name] = root
        return documents


def docx_table(data, with_metadata=False):
    documents = office_xml(data)
    root = documents.get("word/document.xml")
    if root is None:
        reject()
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    if any(
        root.findall(".//w:" + tag, ns)
        for tag in ("instrText", "fldSimple", "object", "altChunk")
    ):
        reject()
    tables = root.findall(".//w:tbl", ns)
    if len(tables) != 1:
        reject()
    rows = [
        [
            "".join(t.text or "" for t in cell.findall(".//w:t", ns))
            for cell in row.findall("w:tc", ns)
        ]
        for row in tables[0].findall("w:tr", ns)
    ]
    if with_metadata:
        # Paragraphs outside the table identify the issuer, never transfer counterparties.
        paragraphs = root.findall("w:body/w:p", ns)
        metadata = "\n".join(
            "".join(t.text or "" for t in p.findall(".//w:t", ns)) for p in paragraphs
        )
        return rows, metadata
    return rows


def docx_rows(data):
    return table(docx_table(data))


def xlsx_rows(data):
    """Read one data-only worksheet with explicit dates and a tabular header."""
    documents = office_xml(data)
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    workbook = documents.get("xl/workbook.xml")
    sheets = [path for path in documents if re.fullmatch(r"xl/worksheets/[^/]+\.xml", path)]
    if workbook is None or len(workbook.findall("s:sheets/s:sheet", ns)) != 1 or len(sheets) != 1:
        reject()
    sheet = documents[sheets[0]]
    if sheet.findall(".//s:f", ns) or sheet.findall(".//s:mergeCell", ns):
        reject()
    if any(path.startswith(("xl/externalLinks/", "xl/connections", "xl/queryTables/")) for path in documents):
        reject()
    strings = documents.get("xl/sharedStrings.xml")
    shared = [] if strings is None else [
        "".join(text.text or "" for text in item.findall(".//s:t", ns))
        for item in strings.findall("s:si", ns)
    ]
    rows = []
    for row in sheet.findall("s:sheetData/s:row", ns):
        values = {}
        for cell in row.findall("s:c", ns):
            ref = re.fullmatch(r"([A-T])([1-9][0-9]{0,6})", cell.get("r", ""))
            if not ref or ref[2] != row.get("r") or ref[1] in values:
                reject()
            kind = cell.get("t", "n")
            raw = cell.findtext("s:v", default="", namespaces=ns)
            if kind == "s":
                if not re.fullmatch(r"[0-9]{1,7}", raw) or int(raw) >= len(shared):
                    reject()
                raw = shared[int(raw)]
            elif kind == "inlineStr":
                raw = "".join(text.text or "" for text in cell.findall(".//s:t", ns))
            elif kind == "n" and raw:
                if not re.fullmatch(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,2})?", raw):
                    reject()
                if re.fullmatch(r"[+-]?[0-9]+\.[0-9]", raw):
                    raw += "0"
            elif kind not in {"n", "d"}:
                reject()
            values[ref[1]] = raw
        if values:
            if len(rows) >= MAX_ROWS + 1:
                reject()
            width = (ord(max(values)) - ord("A") + 1) if not rows else len(rows[0])
            if ord(max(values)) - ord("A") >= width:
                reject()
            rows.append([values.get(chr(ord("A") + index), "") for index in range(width)])
    return table(rows, explicit_direction=True)


def txt_rows(data):
    try:
        rows = list(csv.reader(io.StringIO(text(data)), delimiter="\t", strict=True))
    except csv.Error:
        reject()
    return table(rows, explicit_direction=True)


class Line(str):
    """Text of a PDF line that remembers how far from the margin it started."""

    indent = 0


def brl(value):
    """Some exports print R$ 1,078.68. The currency and two final digits make it unambiguous."""
    return re.sub(
        r"(R\$\s*[+\-−]?\s*)(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})(?![\d.,%])",
        lambda m: m[1] + m[2].replace(",", ".") + "," + m[3], value)


def pdf_line(raw):
    line = Line(brl(raw.strip()))
    line.indent = len(raw) - len(raw.lstrip())
    return line


def pdf_lines(data):
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        reject()
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted or len(reader.pages) > 100:
        reject()
    banned = {
        "/JavaScript",
        "/JS",
        "/OpenAction",
        "/AA",
        "/Launch",
        "/EmbeddedFiles",
        "/RichMedia",
        "/XFA",
        "/AcroForm",
        "/Filespec",
        "/GoToR",
    }
    visited = set()

    def check(obj, depth=0):
        if depth > 60 or len(visited) > 50000:
            reject()
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in visited:
                return
            visited.add(key)
            obj = obj.get_object()
        if isinstance(obj, DictionaryObject):
            if banned.intersection(obj.keys()):
                reject()
            for v in obj.values():
                check(v, depth + 1)
        elif isinstance(obj, ArrayObject):
            for v in obj:
                check(v, depth + 1)

    check(reader.trailer)
    lines = []
    total = 0
    for page in reader.pages:
        s = page.extract_text(extraction_mode="layout")
        if not s.strip():
            raise MissingTextLayer()
        total += len(s)
        if total > MAX_TEXT:
            reject()
        lines.extend(pdf_line(line) for line in s.splitlines() if line.strip())
    return lines


def layout_rows(lines, aliases):
    # Preserve empty cells: credit and debit columns have distinct positions.
    rows, header, boundaries = [], None, []
    for line in lines:
        cells = re.split(r"\s{2,}|\t", line)
        mapped = [column(c, aliases) for c in cells]
        if "date" in mapped and ("amount" in mapped or "credit" in mapped):
            if header is not None and mapped != header:
                reject()
            header = mapped
            boundaries = [0] + [m.end() for m in re.finditer(r"\s{2,}|\t", line)]
            if not rows:
                rows.append(cells)
        elif re.match(r"\d{2}[/.-]\d{2}[/.-]\d{4}|\d{4}-\d{2}-\d{2}", line):
            if header is None:
                reject()
            if len(cells) != len(header) and {"credit", "debit"}.issubset(header):
                # Never split a nonblank token across a column boundary.
                if any(len(line) > i and not line[i-1].isspace() and not line[i].isspace() for i in boundaries[1:]):
                    reject()
                cells = [line[start:end].strip() for start, end in zip(boundaries, boundaries[1:] + [len(line)])]
            rows.append(cells)
        elif header is not None:
            footer = norm(line)
            if not (re.fullmatch(r"(pagina|pag\.)\s*\d+(?:\s*(?:de|/)\s*\d+)?", footer)
                    or re.fullmatch(r"(?:saldo (?:anterior|final)|total de (?:entradas|saidas))[:\s]+(?:r\$\s*)?[+−-]?[\d.,]+", footer)
                    or footer == "extrato"):
                reject()
        elif re.search(r"(?:r\$|[+-]\d+[.,]\d{2}\b)", line, re.I) and not re.match(r"(?i)^saldo (?:anterior|inicial)\b", line):
            reject()
    return rows


def pdf_rows(data):
    return table(layout_rows(pdf_lines(data), ALIASES))


def holder():
    """Account holder given by the API through the worker environment, never logged."""
    return os.environ.get("STATEMENT_HOLDER", "")[:120]


def document_lines(data, fmt):
    """Redacted lines for the optional second reading, through the same safe readers."""
    if fmt == "pdf":
        lines = pdf_lines(data)
    elif fmt in {"csv", "txt"}:
        lines = [line for line in text(data).splitlines() if line.strip()]
        for delimiter in (";", "\t"):
            lines = [line.replace(delimiter, " | ") for line in lines]
        # Comma-separated files quote decimal commas, so split them with the CSV reader.
        if not any(" | " in line for line in lines):
            try:
                lines = [" | ".join(cells) for cells in csv.reader(io.StringIO("\n".join(lines)))]
            except csv.Error:
                reject()
    else:
        return []
    return [redact(line.replace('"', "")) for line in lines[:800]]


def generic(data, fmt):
    """Fallback by content. It reuses the same safe readers, so blocked files stay blocked."""
    if TYPE_CHECKING or __package__:
        from .statement_generic import infer_header, read_lines, read_payment
    else:
        from statement_generic import infer_header, read_lines, read_payment
    if fmt == "pdf":
        lines = pdf_lines(data)
        if any("origem / destino" in norm(line) for line in lines):
            reject()  # A recognized layout with contradictory values must not be reinterpreted.
        readers = [lambda: read_lines(lines, holder()), lambda: read_payment(lines)]
        if any("comprovante" in norm(line) for line in lines[:8]):
            readers.reverse()  # A due date in a receipt is not a movement.
        try:
            return readers[0]()
        except InvalidStatement:
            return readers[1]()
    if fmt == "csv":
        content = text(data)
        for line in content.splitlines()[:30]:
            names = {column(cell.strip('"'), ALIASES) for cell in re.split(r"[;,\t]", line)}
            if "date" in names and names & {"amount", "credit"}:
                reject()
        for delimiter in (";", ",", "\t"):
            try:
                rows = list(csv.reader(io.StringIO(content), delimiter=delimiter, strict=True))
                result = table(infer_header(rows, ALIASES))
            except (csv.Error, InvalidStatement):
                continue
            result.notes["generic_layout"] = 1
            return result
    reject()


def parse(data, fmt, institution=None):
    if not data or len(data) > MAX_BYTES:
        reject()
    parsers = {
        "csv": csv_rows,
        "xml": xml_rows,
        "ofx": ofx_rows,
        "docx": docx_rows,
        "xlsx": xlsx_rows,
        "txt": txt_rows,
        "pdf": pdf_rows,
    }
    if fmt not in parsers:
        reject()
    if TYPE_CHECKING or __package__:
        from .statement_parsers import REGISTRY, BankStrategy, PicPayStrategy, parse_bank
    else:
        from statement_parsers import REGISTRY, BankStrategy, PicPayStrategy, parse_bank
    if institution is not None and fmt in {"xlsx", "txt"}:
        reject()  # This adapter never claims a verified institution.
    try:
        if institution is not None:
            rows = parse_bank(data, fmt, institution)
        elif fmt == "csv":
            first = next(csv.reader(io.StringIO(text(data))), [])
            strategy = REGISTRY["PICPAY"] if [norm(c) for c in first] == PicPayStrategy.HEADER else BankStrategy((), ())
            rows = strategy.csv(data)
        elif fmt == "pdf":
            lines = pdf_lines(data)
            strategy = REGISTRY["PICPAY"] if any("origem / destino" in norm(line) for line in lines) else BankStrategy((), ())
            rows = strategy.pdf(lines)
        else:
            rows = parsers[fmt](data)
    except InvalidStatement as exc:
        if getattr(exc, "code", "unsupported_layout") != "unsupported_layout":
            raise
        rows = generic(data, fmt)
    if not 1 <= len(rows) <= MAX_ROWS:
        reject()
    return rows
