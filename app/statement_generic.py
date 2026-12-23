"""Layout-independent reader: finds movements by content, never by bank template.

Direction must be proven by a sign, a section total, a running balance, a known verb or a
card bill. Monetary lines that cannot be proven are counted and shown to the user, never
guessed and never silently dropped. Text comes from the existing bounded readers.
"""

import re
from datetime import date, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

if TYPE_CHECKING or __package__:
    from . import statement_parser as core
    from .merchant_text import SWEEP, merchant_from, reason_for
else:  # Restricted worker: no application package.
    import statement_parser as core
    from merchant_text import SWEEP, merchant_from, reason_for

MONTHS = {m: i + 1 for i, m in enumerate(
    ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"))}
DATE = re.compile(
    r"^(\d{1,2})(?:\s*[/.\-]\s*(\d{1,2})(?:\s*[/.\-]\s*(\d{4}|\d{2}))?"
    r"|\s*(?:/|de\s|\s)\s*([a-z]{3,9})\.?(?:\s*(?:/|de\s|\s)\s*(\d{4}))?)(?![\d,])\s*", re.I)
AMOUNT = re.compile(
    r"(?<![\w.,/])([+\-−]?)(\s*)(?:R\$\s*)?([+\-−]?)\s*"
    r"(\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2})\s?(\([+\-−]\)|[+\-−](?!\s*\d)|[CD]\b)?(?![\d,%])")
CREDIT = re.compile(r"\b(recebid[oa]|deposito|salario|rendimentos?|resgat[eo]\w*|estorn\w+|devol\w+|reembolso|proventos)\b")
DEBIT = re.compile(r"\b(compra|pagamento|pagto|pag|enviad[oa]|saque|debito|deb|boleto|tarifa|iof|anuidade)\b")
BALANCE = re.compile(r"^(?:s\s?a\s?l\s?d\s?o|sdo)\b")
TOTAL = re.compile(r"^total (?:de |das |dos )?(entradas|creditos|saidas|debitos)\b")
SUMMARY = re.compile(r"^(?:sub)?total\b|\b(limites?|vencimento|pagamento minimo|taxa|cet|encargos|juros ao|lancamentos futuros)\b")
CARD_PAYMENT = re.compile(r"^(?:pagamento (?:recebido|efetuado|de fatura|da fatura)|pagamento em \d|pagto\b)")


def cents(token):
    return int(token.replace(".", "").replace(",", ""))


def line_amounts(text):
    return [cents(m[4]) for m in AMOUNT.finditer(text) if cents(m[4])] or [
        int(whole + part) for whole, part in re.findall(r"(?<![\d.,/])(\d+)\.(\d{2})(?![\d.,/])", text) if int(whole + part)]


def line_dates(text):
    """Every (day, month, year or None) written in a line."""
    found = [(int(d), int(m), int(y)) for y, m, d in re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)]
    found += [(int(d), int(m), (int(y) + 2000 if len(y) == 2 else int(y)) if y else None)
              for d, m, y in re.findall(r"(?<![\d/])(\d{1,2})[/.](\d{1,2})(?:[/.](\d{4}|\d{2}))?(?![\d,])", text)]
    for d, name, y in re.findall(r"\b(\d{1,2})\s*(?:/|de\s|\s)\s*([a-z]{3,9})\.?(?:\s*(?:/|de\s|\s)\s*(\d{4}))?", core.norm(text)):
        if name[:3] in MONTHS:
            found.append((int(d), MONTHS[name[:3]], int(y) if y else None))
    return [(d, m, y) for d, m, y in found if 1 <= d <= 31 and 1 <= m <= 12]


def signed(match):
    """Return cents and explicit direction. A spaced dash may be only a separator."""
    lead, gap, inner, digits, tail = match.groups()
    mark = (tail or inner or lead or "").strip("()")
    direction = {"C": 1, "D": -1, "+": 1, "-": -1, "−": -1}.get(mark.upper(), 0)
    weak = bool(lead and gap and not inner and not tail)
    return cents(digits), direction, weak


def today():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def latest_date(lines):
    found = []
    for d, m, y in re.findall(r"\b(\d{2})/(\d{2})/(\d{4})\b", "\n".join(lines)):
        try:
            found.append(date(int(y), int(m), int(d)))
        except ValueError:
            continue
    past = [d for d in found if date(2000, 1, 1) <= d <= today()]
    return max(past) if past else None


def read_date(match, reference):
    d, m, y, name, named_year = match.groups()
    month = int(m) if m else MONTHS.get(core.norm(name)[:3])
    if not month:
        return None
    year = y or named_year
    try:
        if year:
            value = date(int(year) + (2000 if len(year) == 2 else 0), month, int(d))
        elif reference is None:
            return None  # Never invent a year without a full date in the document.
        else:
            value = date(reference.year, month, int(d))
            if value > reference:
                value = date(reference.year - 1, month, int(d))
    except ValueError:
        return None
    return value if date(2000, 1, 1) <= value <= today() else None


def is_card_bill(lines):
    text = core.norm("\n".join(lines))
    return "fatura" in text and ("vencimento" in text or "pagamento minimo" in text)


CODES = re.compile(r"^(?:[\d.\-/]+(?:\s+|$))+")
DETAIL = re.compile(r"^(\d{1,2}/\d{1,2})(?:/\d{2,4})?\s+(\d{2}:\d{2})(?::\d{2})?\b\s*(.*)$")
PAGE = re.compile(r"^(?:cliente|periodo|agencia|conta|extrato|pagina|lancamentos|dia\b|data\b|hora\b|cpf|cnpj|documento emitido)")
OWNER = re.compile(r"^(?:cliente|titular|nome)\s*:\s*(.+)$", re.I)


def owner_of(lines):
    found = next((m for line in lines[:12] if (m := OWNER.match(line))), None)
    return re.split(r"\s{3,}|\d", found[1])[0].strip() if found else ""


def solve(events):
    """Use every stated balance: opening + movements = balance.

    One unknown direction between two balances is found by arithmetic, never guessed.
    Returns True when all balances match, False on a mismatch, None without two balances.
    """
    previous, segment, checked, matches = None, [], 0, 0
    for kind, value in events:
        if kind == "item":
            segment.append(value)
            continue
        if previous is not None:
            unknown = [i for i in segment if not i["direction"]]
            known = sum(i["cents"] * i["direction"] for i in segment)
            if 0 < len(unknown) <= 10:
                gap, answers = value - previous - known, []
                for mask in range(1 << len(unknown)):
                    signs = [1 if mask >> n & 1 else -1 for n in range(len(unknown))]
                    if sum(i["cents"] * s for i, s in zip(unknown, signs)) == gap:
                        answers.append(signs)
                        if len(answers) > 1:
                            break
                if len(answers) == 1:
                    for item, sign in zip(unknown, answers[0]):
                        item.update(direction=sign, proof="balance")
            if any(not i["direction"] for i in segment):
                previous, segment = value, []  # Still ambiguous: neither proof nor mismatch.
                continue
            checked += 1
            matches += sum(i["cents"] * i["direction"] for i in segment) == value - previous
        previous, segment = value, []
    return matches == checked if checked else None


def read_lines(lines, owner=""):
    lines = [line.strip() for line in lines if line.strip()]
    reference, card = latest_date(lines), is_card_bill(lines)
    owner = owner_of(lines) or owner
    items, unread, events, mismatch = [], [], [], False
    current = section = expected = None
    group, text_before, started, finished, attach = [], "", False, False, None

    def close():
        nonlocal expected, group, mismatch
        if expected is not None and sum(i["cents"] for i in group) != expected:
            mismatch = True
        expected, group = None, []

    for number, line in enumerate(lines):
        detail = DETAIL.match(line)
        if detail and not AMOUNT.search(line):  # Second line of a movement: when and with whom.
            if attach is not None:
                attach["detail"], attach["clock"] = detail[3], detail[2]
                attach["same_day"] = detail[1] == f"{attach['date']:%d/%m}"
            continue
        match, own_date = DATE.match(line), False
        if match and (value := read_date(match, reference)):
            if value != current:
                close()
                section = None
            current, own_date, started, finished = value, True, True, False
            line = line[match.end():]
            second = DATE.match(line)
            if second and second.group(2) and read_date(second, reference):
                line = line[second.end():]
        found = list(AMOUNT.finditer(line))
        label = CODES.sub("", line[:found[0].start()] if found else line).strip(" -|")
        plain = core.norm(label)
        if BALANCE.match(plain):
            if found and (own_date or not finished):
                value, direction, _ = signed(found[-1])
                balance = value * (direction or 1)
                events.append(("balance", balance))
            finished = plain in {"saldo", "s a l d o", "saldo final", "saldo atual"}
            attach, text_before = None, ""
            continue
        total = TOTAL.match(plain)
        if total:
            if started:
                close()
                section = 1 if total[1] in {"entradas", "creditos"} else -1
                expected = signed(found[0])[0] if found else None
            continue
        if not found:
            if PAGE.match(plain):
                attach, text_before = None, ""
            else:
                if attach is not None and len(attach["detail"]) < 80:
                    attach["detail"] = (attach["detail"] + " " + label).strip()
                text_before = label
            continue
        if SUMMARY.search(plain) or not started or (finished and not own_date):
            continue
        value, direction, weak = signed(found[0])
        if not value:
            continue
        if len(found) > 2 or value > 10_000_000_000 or not (own_date or section or direction):
            unread.append(number)
            continue
        label = label or text_before
        plain = core.norm(label)
        verb = 1 if CREDIT.search(plain) else -1 if DEBIT.search(plain) else 0
        payment = card and CARD_PAYMENT.search(plain)
        if weak and verb > 0:
            direction = 0
        if card:
            direction = 1 if payment or direction < 0 or verb > 0 else -1
        item = {"date": current, "cents": value, "direction": direction or section or 0, "verb": verb,
                "label": label, "line": number, "detail": "", "clock": "", "same_day": False,
                "proof": "card" if card else "sign" if direction else "section" if section else "verb",
                "balance": None, "payment": bool(payment)}
        items.append(item)
        events.append(("item", item))
        if len(found) == 2:
            amount, sign, _ = signed(found[1])
            item["balance"] = amount * (sign or 1)
            events.append(("balance", item["balance"]))
        if section:
            group.append(item)
        attach, text_before = item, ""
    close()
    if items and items[0]["date"] > items[-1]["date"]:
        # Newest first: the balance after a movement comes before the movements that explain it.
        events = descending(events)
    balanced = solve(events)
    rows, sweeps = [], 0
    for item in items:
        direction = item["direction"] or item["verb"]
        if not direction:
            unread.append(item["line"])
            continue
        if SWEEP.search(core.norm(item["label"])):
            sweeps += 1  # Automatic savings of the same account: neither income nor expense.
            continue
        row = {"on_date": item["date"].isoformat(), "amount_cents": item["cents"],
               "kind": "income" if direction > 0 else "expense",
               "line": item["line"], "proof": item["proof"]}
        text = f"{item['label']} {item['detail']}".strip()
        if item["payment"]:
            row["review_reason"] = "card_payment"
        elif not card and (reason := reason_for(text, owner)):
            row["review_reason"] = reason
        context = {}
        merchant = merchant_from(text, card=card and direction < 0)
        if merchant:
            context["merchant"] = merchant
        if item["same_day"]:
            context.update(core.extract_context({"time": item["clock"]}, row["on_date"]))
        if context:
            row["context"] = context
        rows.append(row)
    if not rows or len(rows) > core.MAX_ROWS:
        core.reject()
    notes = {"generic_layout": 1}
    if unread:
        notes.update(unread_lines=len(unread), unread_index=sorted(unread))
    if sweeps:
        notes["sweep_rows"] = sweeps
    if mismatch or balanced is False:
        notes["totals_mismatch"] = 1
    elif balanced:
        notes["balanced"] = 1
    return core.Rows(rows, notes)


def descending(events):
    """Turn newest-first pairs (movement, balance after it) into chronological order."""
    pairs, pending = [], []
    for event in events:
        if event[0] == "item":
            if pending:
                pairs.append(pending)
            pending = [event]
        else:
            pending.append(event)
    pairs.append(pending)
    return [event for pair in reversed(pairs) for event in pair]


def infer_header(rows, aliases):
    """Name columns from their values. Two monetary columns require balance arithmetic."""
    rows = [r for r in rows if any(c.strip() for c in r)]
    width = max((len(r) for r in rows), default=0)
    if not 2 <= width <= 20:
        core.reject()

    def parses(value, reader):
        try:
            reader(value)
            return True
        except (core.InvalidStatement, ValueError):
            return False

    def money(value):
        return core.money(value, "," in value or "." not in value)

    body = [r for r in rows if len(r) == width and any(parses(c, core.day) for c in r)]
    if not body:
        core.reject()
    dates = [i for i in range(width) if all(parses(r[i], core.day) for r in body)]
    amounts = [i for i in range(width) if i not in dates
               and all(re.search(r"[,.]\d{2}\s*$", r[i].strip()) and parses(r[i], money) for r in body)]
    amount = None
    if len(amounts) == 1:
        amount = amounts[0]
    elif len(amounts) == 2 and len(body) > 1:
        def proves(a, b):
            return all(money(y[b]) - money(x[b]) == money(y[a]) for x, y in zip(body, body[1:])) or all(
                money(x[b]) - money(y[b]) == money(x[a]) for x, y in zip(body, body[1:]))
        proven = [a for a, b in (amounts, amounts[::-1]) if proves(a, b)]
        amount = proven[0] if len(proven) == 1 else None
    if not dates or amount is None:
        core.reject()
    texts = [i for i in range(width) if i not in dates and i not in amounts]
    longest = max(texts, key=lambda i: sum(len(r[i]) for r in body), default=None)
    names = {dates[0]: "date", amount: "amount", longest: "description"}
    header = [names.get(i, f"column-{i}") for i in range(width)]
    return [header, *body]
