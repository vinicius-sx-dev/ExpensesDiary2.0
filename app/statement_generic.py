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
CREDIT = re.compile(r"\b(recebid[oa]|recebimento|deposito|salario|rendimentos?|resgat[eo]\w*|estorn\w+|devol\w+|reembolso|proventos)\b")
DEBIT = re.compile(r"\b(compra|pagamento|pagto|pag|enviad[oa]|saque|debito|deb|boleto|tarifa|iof|anuidade)\b")
BALANCE = re.compile(r"^(?:s\s?a\s?l\s?d\s?o|sdo)\b")
TOTAL = re.compile(r"^total (?:de |das |dos )?(entradas|creditos|saidas|debitos)\b")
GRAND_TOTAL = re.compile(r"^(?:sub)?total\b")
CHARGES = re.compile(r"\b(encargos|juros|iof|multa)\b")
SUMMARY = re.compile(r"^(?:sub)?total\b|\b(limites?|vencimento|pagamento minimo|taxa|cet|encargos|juros ao|lancamentos futuros)\b")
CARD_PAYMENT = re.compile(r"^(?:pagamento (?:recebido|efetuado|de fatura|da fatura)|pagamento em \d|pagto\b)")


IGNORED_BALANCE = re.compile(r"\b(bloq\w*|vinculad\w*|sacavel|limite|investid\w*|poupanca)\b")
OPENING = re.compile(r"\b(anterior|inicial|abertura|ant)\b")
CLOSING = re.compile(r"\bfinal\b(?! do dia)|\bfechamento\b")
NOW = re.compile(r"\b(atual|disponivel|total|resumido|em conta)\b")
DAY_TOTAL = re.compile(r"^total do dia\b")
WEEKDAY = re.compile(r"^(?:segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)(?:-feira)?,?\s+(?=\d)", re.I)
PERIOD = re.compile(r"\s*(?:a|ate|à|até|-)\s+\d{1,2}\s*(?:/|de\s|\s|-)", re.I)
PRINTED = re.compile(r"^\d{2}/\d{2}/\d{2,4},\s*\d{1,2}:\d{2}")
CLOCK = re.compile(r"^(\d{2}:\d{2})(?::\d{2})?(?:\s+|$)")
MONTH_TITLE = re.compile(r"\b(?:movimentos|periodo:?)\s+([a-z]{3,9})\s*/\s*(\d{4})\b")
DAY_COLUMN = re.compile(r"^dia\s+(?:historico|lancamento|descricao)\b")
DAY = re.compile(r"^(\d{2})\s+(?=[^\d\s/.,\-])")
CELL = re.compile(r"\S+(?:\s\S+)*")
TYPE_CELL = re.compile(r"(?:^|\s{2,})(credito|debito|entrada|saida)(?=\s{2,}|$)")
ROLES = (
    ("both", re.compile(r"^(?:entradas? ?/ ?saidas?|debitos? ?/ ?creditos?|creditos? ?/ ?debitos?)\b")),
    ("credit", re.compile(r"^(?:creditos?|entradas?)(?: \(?r\$\)?)?$")),
    ("debit", re.compile(r"^(?:debitos?|saidas?)(?: \(?r\$\)?)?$")),
    ("balance", re.compile(r"^saldo\b")),
    ("amount", re.compile(r"^valor(?: \(?r\$\)?)?$")),
    ("date", re.compile(r"^(?:data|dia)\b")),
)


def cents(token):
    return int(token.replace(".", "").replace(",", ""))


def line_amounts(text):
    text = core.brl(text)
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
    for d, m, y in re.findall(r"\b(\d{2})[/.\-](\d{2})[/.\-](\d{4})\b", "\n".join(lines)):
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
    Returns how many intervals matched, how many were checked and how many had movements.
    An interval without any possible answer is a contradiction and counts as not matched.
    """
    previous, segment, checked, matches, proved, unclear = None, [], 0, 0, 0, 0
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
                hinted = [i.get("hint", 0) for i in unknown]
                if len(answers) > 1 and hinted in answers:
                    answers = [hinted]  # The words choose between arithmetically valid answers.
                if not answers:
                    checked += 1
                if len(answers) == 1:
                    for item, sign in zip(unknown, answers[0]):
                        item.update(direction=sign, proof="balance")
            if any(not i["direction"] for i in segment):
                unclear += 1  # Not explained by the balances, so the file is not proven.
                previous, segment = value, []
                continue
            checked += 1
            good = sum(i["cents"] * i["direction"] for i in segment) == value - previous
            matches += good
            proved += good and bool(segment)
        previous, segment = value, []
    return matches, checked, 0 if unclear else proved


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


def by_day(events, newest_first):
    """A day title may state the balance before listing the movements of that day."""
    days: dict = {}
    for event in events:
        days.setdefault(event[3] or date.min, ([], []))[event[2] == "day"].append(event)
    return [event[:2] for day in sorted(days) for event in
            (descending(days[day][0]) if newest_first else days[day][0]) + days[day][1][-1:]]


def prove(events, items, opening, closing):
    """Try the possible reading orders and keep the one confirmed by arithmetic."""
    first = next((n for n, e in enumerate(events) if e[0] == "item"), 0)
    starts = [e[1] for e in events if e[2] == "opening"]
    ends = [e[1] for e in events if e[2] == "closing"]
    before = starts[:1] if starts else [] if opening is None else [opening]
    after = ends[-1:] if ends else [] if closing is None else [closing]
    head, tail = [("balance", v) for v in before], [("balance", v) for v in after]
    body = [e for e in events if e[2] not in {"opening", "closing"}]
    natural = head + [e[:2] for n, e in enumerate(events) if e[2] != "closing" and (e[2] != "opening" or n > first)] + tail
    backwards = head + [e[:2] for e in descending(body)] + tail
    options = [natural, head + by_day(body, False) + tail, head + by_day(body, True) + tail, backwards]
    if items[0]["date"] > items[-1]["date"]:
        options.reverse()
    original = [(i["direction"], i["proof"]) for i in items]

    def attempt(option):
        for item, (direction, proof) in zip(items, original):
            item.update(direction=direction, proof=proof)
        return solve(option)

    results = []
    for option in options:
        matches, checked, proved = attempt(option)
        if checked and matches == checked and proved:
            return True
        results.append((matches, -checked))
    best = max(range(len(options)), key=lambda n: results[n])
    matches, checked, _ = attempt(options[best])
    return False if matches < checked else None


def columns_of(line):
    """Positions of the monetary columns named by a table header."""
    if AMOUNT.search(line):
        return []
    found = []
    for cell in CELL.finditer(line):
        name = core.norm(cell[0])
        role = next((role for role, pattern in ROLES if pattern.match(name)), None)
        if role:
            start = getattr(line, "indent", 0) + cell.start()
            found.append((role, start, start + len(cell[0])))
    return found if len({role for role, *_ in found}) > 1 else []


def role_at(columns, start, end):
    """Column of an amount, or None when two columns are about equally close."""
    money = [c for c in columns if c[0] != "date"]
    near = sorted((max(left - end, start - right, 0), abs(end - right), role) for role, left, right in money)
    if not near or len(near) > 1 and near[0][0] and near[1][0] - near[0][0] < 2:
        return None
    return near[0][2]


def summary_values(line, summary):
    """Labels and values printed before the movements: opening, closing and period totals."""
    end = 0
    for match in AMOUNT.finditer(line):
        label = core.norm(line[end:match.start()]).strip(" :.-")
        end = match.end()
        for word in ("saldo", "entradas", "saidas"):
            if word in label:
                label = label[label.rfind(word):]
        value, direction, _ = signed(match)
        if label.startswith("saldo") and not IGNORED_BALANCE.search(label):
            key = "opening" if OPENING.search(label) else "closing" if CLOSING.search(label) else None
            if key:
                summary.setdefault(key, value * (direction or 1))
        elif label.startswith(("entradas", "saidas")):
            summary.setdefault(label.split()[0].strip(":"), value)


def table_start(lines, reference):
    """Index of the first table header, unless movements were already listed before it."""
    for number, line in enumerate(lines):
        columns = {role for role, *_ in columns_of(line)}
        if "date" in columns and len(columns) > 1:
            return number
        match = DATE.match(line)
        if match and AMOUNT.search(line) and read_date(match, reference) and "saldo" not in core.norm(line):
            return 0
    return 0


def read_lines(lines, owner=""):
    lines = [core.pdf_line(line) if not isinstance(line, core.Line) else line for line in lines if line.strip()]
    reference, card = latest_date(lines), is_card_bill(lines)
    owner = owner_of(lines) or owner
    items, unread, events, mismatch = [], [], [], False
    current = section = expected = month = None
    group, text_before, started, finished, attach = [], "", False, False, None
    columns: list = []
    summary: dict = {}
    day_column = heading = False
    start = 0 if card else table_start(lines, reference)
    if any(MONTH_TITLE.search(core.norm(line)) for line in lines[:40]):
        reference = reference or today()

    def close():
        nonlocal expected, group, mismatch
        if expected is not None and sum(i["cents"] for i in group) != expected:
            mismatch = True
        expected, group = None, []

    for number, line in enumerate(lines):
        plain = core.norm(line)
        title = MONTH_TITLE.search(plain)
        if title and title[1][:3] in MONTHS and not AMOUNT.search(line):
            month = (int(title[2]), MONTHS[title[1][:3]])
            continue
        if number < start or PRINTED.match(line):
            summary_values(line, summary)
            continue
        header = columns_of(line)
        if header:
            columns = header
            day_column = day_column or bool(DAY_COLUMN.match(plain))
            attach, text_before = None, ""
            continue
        if DAY_COLUMN.match(plain):
            day_column = True
            continue
        detail = DETAIL.match(line)
        if detail and not AMOUNT.search(line):  # Second line of a movement: when and with whom.
            if attach is not None:
                attach["detail"], attach["clock"] = detail[3], detail[2]
                attach["same_day"] = detail[1] == f"{attach['date']:%d/%m}"
            continue
        offset, whole = getattr(line, "indent", 0) + len(line), line
        clock = CLOCK.match(line)
        if clock:
            line = line[clock.end():]
            if not line:
                if attach is not None and not attach["clock"]:
                    attach.update(clock=clock[1], same_day=True)
                continue
        weekday = WEEKDAY.match(line)
        if weekday:
            line = line[weekday.end():]
        match, own_date, value = DATE.match(line), False, None
        if match and PERIOD.match(line[match.end() - 1:]) and not AMOUNT.search(line):
            continue  # "01 de julho a 31 de julho" names the period, not a movement.
        by_number = DAY.match(line) if day_column and month else None
        if by_number and month:
            match, length = by_number, by_number.end()
            try:
                value = date(*month, int(match[1]))
            except ValueError:
                value = None
        elif match:
            value, length = read_date(match, reference), match.end()
        if match and value:
            if value != current:
                close()
                section = None
            current, own_date, started, finished = value, True, True, False
            line = line[length:]
            heading = day_column or not line.strip() or core.norm(line).startswith("saldo do dia")
            second = DATE.match(line)
            if second and second.group(2) and read_date(second, reference):
                line = line[second.end():]
        found = list(AMOUNT.finditer(line))
        offset -= len(line)
        raw_label = line[:found[0].start()] if found else line
        label = CODES.sub("", raw_label).strip(" -|")
        plain = core.norm(label)
        roles = [role_at(columns, offset + m.start(4), offset + m.end(4)) for m in found]
        if BALANCE.match(plain):
            if found and (own_date or not finished) and not IGNORED_BALANCE.search(plain):
                amount, direction, _ = signed(found[0] if own_date and heading else found[-1])
                tag = "opening" if OPENING.search(plain) else "closing" if CLOSING.search(plain) else "day"
                if tag != "day" or own_date or items or not NOW.search(plain):
                    events.append(("balance", amount * (direction or 1), tag, current))
            finished = plain in {"saldo", "s a l d o", "saldo final", "saldo atual"}
            attach, text_before = None, ""
            continue
        if DAY_TOTAL.match(plain):
            if found and roles[-1] == "balance":
                amount, direction, _ = signed(found[-1])
                events.append(("balance", amount * (direction or 1), "day", current))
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
        if not started or not items and not own_date and re.search(r"\bsaldo\b", core.norm(whole)):
            summary_values(whole, summary)
            continue
        placed = {"credit": 1, "debit": -1}.get(roles[0], 0) if {"credit", "debit"} <= {c[0] for c in columns} else 0
        # A dated fee is a movement even when its words also appear in summaries.
        listed = not card and (own_date or placed and CHARGES.search(plain))
        if (GRAND_TOTAL if listed else SUMMARY).search(plain) or (finished and not own_date):
            continue
        value, direction, weak = signed(found[0])
        kind = TYPE_CELL.findall(core.norm(raw_label))
        typed = 0 if len(kind) != 1 else 1 if kind[0] in {"credito", "entrada"} else -1
        if own_date and not label and not text_before and not direction and len(found) == 1 and not placed:
            events.append(("balance", value, "day", current))
            continue
        if not value:
            continue
        extra = len(found) > 2 and not (roles[0] in {"amount", "both", "credit", "debit"} and set(roles[1:]) == {"balance"})
        if extra or value > 10_000_000_000 or not (own_date or section or direction or placed or typed or heading):
            unread.append(number)
            continue
        if typed and direction and typed != direction:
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
        elif not direction:
            direction = typed or placed
        item = {"date": current, "cents": value, "direction": direction or section or 0, "verb": verb,
                "label": label, "line": number, "detail": "", "clock": clock[1] if clock else "",
                "same_day": bool(clock), "signed": bool(signed(found[0])[1]) and not weak,
                "proof": "card" if card else "sign" if direction else "section" if section else "verb",
                "balance": None, "payment": bool(payment)}
        items.append(item)
        events.append(("item", item, "item", current))
        if len(found) > 1:
            amount, sign, _ = signed(found[1])
            item["balance"] = amount * (sign or 1)
            events.append(("balance", item["balance"], "row", current))
        if section:
            group.append(item)
        attach, text_before = item, ""
    close()
    # Files that print "-" only on money out leave money in without a sign.
    minus_only = not card and {i["direction"] for i in items if i["signed"]} == {-1}
    for item in items:
        item["hint"] = item["verb"] or int(minus_only)
    balanced = prove(events, items, summary.get("opening"), summary.get("closing")) if items else None
    rows, sweeps, flow = [], 0, {1: 0, -1: 0}
    for item in items:
        direction = item["direction"]
        if not direction and minus_only and item["verb"] < 0:
            unread.append(item["line"])  # The words say money out and the missing sign says money in.
            continue
        if not direction and minus_only:
            direction, item["proof"] = 1, "convention"
        direction = direction or item["verb"]
        if not direction:
            unread.append(item["line"])
            continue
        flow[direction] += item["cents"]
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
    if balanced is None and {"entradas", "saidas"} <= set(summary) and not unread:
        balanced = (flow[1], flow[-1]) == (summary["entradas"], summary["saidas"]) or None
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


PAYMENT = re.compile(r"\bcomprovante\b|^pix (?:enviado|recebido)$|^quem recebeu$", re.M)
PAID_ON = re.compile(r"^(?:\(=\) ?)?data(?: e hora)?(?: d[oae] (?:pagamento|transferencia|operacao|transacao|debito)\b|\s*:|$)")
PAID = (re.compile(r"^(?:\(=\) ?)?valor (?:d[oae] (?:pagamento|transferencia)|pago|total)\b"), re.compile(r"^valor\s*(?:\(r\$\))?:?(?:\s|$)"),
        re.compile(r"^(?:pix|transferencia|ted) (?:enviad|recebid)[oa]$"))


def read_payment(lines):
    """A receipt with one payment: labels and values in the same line or in the next ones."""
    names = [core.norm(line) for line in lines]
    if len(lines) > 120 or not PAYMENT.search("\n".join(names)):
        core.reject()
    reference = latest_date(lines)

    def after(pattern, reader):
        found = []
        for number, name in enumerate(names):
            if pattern.search(name):
                found.append(next((v for text in lines[number:number + 3] if (v := reader(text))), None))
        return {v for v in found if v}

    def written(text):
        days = [d for d in line_dates(text) if d[2]]
        try:
            return date(days[0][2], days[0][1], days[0][0]) if days else None
        except ValueError:
            return None

    days = after(PAID_ON, written)
    values: set = next((v for pattern in PAID if (v := after(pattern, lambda t: next(iter(line_amounts(t)), None)))), set())
    if len(days) != 1 or len(values) != 1 or reference is None:
        core.reject()
    day, value = days.pop(), values.pop()
    if not date(2000, 1, 1) <= day <= today() or value > 10_000_000_000:
        core.reject()
    received = any(re.match(r"^(?:pix|transferencia|ted) recebid[oa]$|^comprovante de recebimento", n) for n in names[:12])
    payee = next((n for n, name in enumerate(names) if re.match(r"^(?:favorecido|quem recebeu|destino|beneficiario|para)\b", name)), None)
    row = {"on_date": day.isoformat(), "amount_cents": value, "kind": "income" if received else "expense", "proof": "receipt"}
    for text in lines[payee:payee + 4] if payee is not None and not received else []:
        name = re.sub(r"^(?:favorecido|nome|benefici[aá]rio|para)\s*:?\s*", "", text, flags=re.I)
        merchant = merchant_from("pix " + name)
        if merchant:
            row["context"] = {"merchant": merchant}
            break
    return core.Rows([row], {"generic_layout": 1})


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
