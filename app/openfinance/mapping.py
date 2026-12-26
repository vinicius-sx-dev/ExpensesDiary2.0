"""Pure translation from the provider's movement to the diary's vocabulary."""

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from app.merchant_text import INTERNAL, SWEEP, clean, fold, is_owner, known, merchant_from

ZONE = ZoneInfo("America/Sao_Paulo")
# Names used by the provider's optional categorizer. Unknown names simply give no hint.
CATEGORIES = {
    "groceries": "mercado", "eating out": "restaurante", "food delivery": "delivery", "food and drinks": "restaurante",
    "taxi and ride-hailing": "aplicativo", "public transportation": "transporte_publico", "gas stations": "gasolina",
    "parking": "estacionamento", "tolls and in vehicle payment": "pedagio", "vehicle maintenance": "manutencao_veiculo",
    "vehicle insurance": "seguro_veiculo", "pharmacy": "medicamentos", "hospital clinics and labs": "exames",
    "dentist": "dentista", "health insurance": "plano_saude", "rent": "aluguel", "electricity": "energia", "water": "agua",
    "internet": "internet", "mobile": "telefonia", "telecommunications": "telefonia", "houseware": "moveis",
    "video streaming": "streaming", "music streaming": "streaming", "digital services": "servicos_digitais",
    "gaming": "jogos", "tickets": "eventos", "cinema, theater and concerts": "eventos", "travel": "viagem",
    "airport and airlines": "viagem", "accommodation": "viagem", "gyms and fitness centers": "academia",
    "clothing": "roupas", "pet supplies and vet": "racao", "bookstore": "livros", "school": "mensalidade",
    "university": "mensalidade", "online courses": "cursos", "donations": "doacoes", "taxes": "impostos",
    "interests charged": "juros", "account fees": "juros", "late payment and overdraft costs": "juros",
    "loans": "dividas", "insurance": "seguros", "life insurance": "seguros",
    "salary": "salario", "retirement": "beneficios", "government aid": "beneficios", "entrepreneurial activities": "freelance",
}
CARD_BILL = re.compile(r"\b(pag\w*|pgto|pagto|debito|deb)\b.*\b(fatura|cartao)\b|\bfatura\b.*\b(cartao|paga)\b")
CARD_PAYMENT = re.compile(r"\b(pagamento|pagto|pgto)\b")


def cents(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return None
        return int((abs(number) * 100).to_integral_value(ROUND_HALF_UP))
    except (InvalidOperation, TypeError, ValueError):
        return None


def signed_cents(value):
    amount = cents(value)
    return 0 if amount is None else -amount if Decimal(str(value)) < 0 else amount


def local_moment(value):
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return moment.astimezone(ZONE) if moment.tzinfo else moment.replace(tzinfo=ZONE)


def digits(value):
    return re.sub(r"\D", "", str(value or ""))


def translate(raw, account, today, owner=""):
    """Return the few fields the diary needs, or None when the movement cannot be used."""
    try:
        moment = local_moment(raw["date"])
        amount = raw["amount"]
        if raw.get("currencyCode", "BRL") != "BRL":
            amount = raw.get("amountInAccountCurrency")
            if account.get("currencyCode", "BRL") != "BRL" or amount is None:
                return None
        value = cents(amount)
        if not value or value > 10_000_000_000 or raw.get("type") not in {"DEBIT", "CREDIT"}:
            return None
        day = moment.date()
        if day < date(2000, 1, 1):
            return None
        card = account["type"] == "CREDIT"
        kind = "income" if raw["type"] == "CREDIT" else "expense"
        # Purchases on an open bill are PENDING, yet they already happened.
        pending = raw.get("status") == "PENDING" and not card or day > today
        text = " ".join(str(raw.get("descriptionRaw") or raw.get("description") or "").split())[:240]
        plain = fold(text)
        category = fold(raw.get("category") or "")
        payment = raw.get("paymentData") or {}
        other = payment.get("receiver" if kind == "expense" else "payer") or {}
        document = digits((other.get("documentNumber") or {}).get("value"))
        holder = digits(account.get("taxNumber"))
        special = None
        if card and kind == "income" and (CARD_PAYMENT.search(plain) or raw.get("operationType") == "PAGAMENTO_FATURA"):
            special = "card_payment"
        elif not card and kind == "expense" and (CARD_BILL.search(plain) or category == "credit card payment"):
            special = "card_payment"
        elif not card and SWEEP.search(plain):
            special = "sweep"
        elif not card and (INTERNAL.search(plain) or category in {"investments", "automatic investment", "fixed income"}):
            special = "savings"
        elif not card and ((document and document == holder) or category == "same person transfer"
                           or is_owner(other.get("name") or "", account.get("owner") or owner)):
            special = "own_transfer"
        merchant_data = raw.get("merchant") or {}
        named = clean(str(merchant_data.get("name") or merchant_data.get("businessName") or ""))
        merchant = known(text)[0] or named or merchant_from(text, card=card and kind == "expense")
        hint = CATEGORIES.get(category)
        result = {"on_date": day.isoformat(), "amount_cents": value, "kind": kind, "pending": pending,
                  "special": special, "merchant": merchant[:120], "hint": hint, "clock": None}
        stamp = (raw.get("creditCardMetadata") or {}).get("transactionDateTime")
        if stamp:
            exact = local_moment(stamp)
            if exact.date() == day:
                result["clock"] = exact.isoformat()
        return result
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return None


def loan_summary(raw):
    """Explainable fields for comparison. Contract numbers are not kept."""
    try:
        rates = raw.get("interestRates") or []
        rate = next((r for r in rates if r.get("preFixedRate") is not None), {})
        value = Decimal(str(rate.get("preFixedRate"))) if rate else None
        if value is not None and rate.get("taxPeriodicity") == "YEARLY":
            value = Decimal(str((1 + float(value)) ** (1 / 12) - 1))
        installments, payments = raw.get("installments") or {}, raw.get("payments") or {}
        balance = cents(payments.get("contractOutstandingBalance"))
        months = installments.get("contractRemainingNumber") or installments.get("dueInstallments")
        return {
            "name": str(raw.get("productName") or "Empréstimo")[:80],
            "payroll": "CONSIGNA" in str(raw.get("type") or "").upper() and "SEM_CONSIGNA" not in str(raw.get("type") or "").upper(),
            "monthly_percent": round(float(value * 100), 4) if value is not None and 0 <= value <= Decimal("0.5") else None,
            "cet_percent": round(float(raw["CET"]) * 100, 2) if raw.get("CET") is not None else None,
            "balance_cents": balance, "remaining_installments": int(months) if months else None,
        }
    except (ValueError, TypeError, ArithmeticError, AttributeError):
        return None
