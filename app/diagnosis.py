"""Explainable budget findings and credit comparison. Rules only; nothing is contracted."""

import json
from datetime import timedelta
from decimal import Decimal, getcontext
from pathlib import Path

from app.categories import GROUPS, UNCATEGORIZED
from app.reporting import summarize_period
from app.reserves import reserve_total

getcontext().prec = 28
RATES = json.loads((Path(__file__).parent / "advisor" / "credit_rates.json").read_text(encoding="utf-8"), parse_float=Decimal)
LABELS = {slug: label for items in GROUPS.values() for slug, label in items}
FIXED = {slug for slug, _ in GROUPS["Moradia"]} | {"mensalidade", "plano_saude", "creche"}
DEBT = {"dividas", "juros"}
PAYROLL = {"clt": "payroll_private", "servidor": "payroll_public", "inss": "payroll_inss"}


def finding(code, severity, title, detail, action, amount=None):
    return {"code": code, "severity": severity, "title": title, "detail": detail, "action": action, "amount_cents": amount}


def percent(part, total):
    return round(part * 100 / total) if total > 0 else 0


def by_category(period):
    return {c["category"]: c["amount_cents"] for c in period["categories"] if c["kind"] == "expense" and c["amount_cents"] > 0}


def diagnose(db, uid, as_of, declared_income=None):
    recent = summarize_period(db, uid, as_of - timedelta(days=29), as_of)
    before = summarize_period(db, uid, as_of - timedelta(days=89), as_of - timedelta(days=30))
    now, past = by_category(recent), by_category(before)
    spent = sum(now.values())
    income = declared_income or recent["income_cents"]
    result = []
    if spent <= 0:
        return {"start": recent["start"], "end": recent["end"], "expense_cents": 0, "income_cents": income, "findings": [
            finding("no_data", "info", "Ainda faltam lançamentos", "Não há despesas nos últimos 30 dias.",
                    "Importe um extrato ou registre um gasto.")]}
    if income and spent > income:
        result.append(finding("deficit", "high", "Você gastou mais do que recebeu",
                              f"As despesas equivalem a {percent(spent, income)}% da renda considerada.",
                              "Comece pelo maior gasto não essencial da lista.", spent - income))
    debt = sum(now.get(slug, 0) for slug in DEBT)
    if income and debt * 100 >= income * 30:
        result.append(finding("debt_load", "high", "Dívidas comprometem boa parte da renda",
                              f"Dívidas e juros somam {percent(debt, income)}% da renda considerada.",
                              "Compare as taxas dos seus contratos e evite novo crédito para despesas do mês.", debt))
    if now.get("juros"):
        result.append(finding("interest", "high", "Você pagou juros ou tarifas",
                              "Esse valor não compra nada e tende a crescer se a dívida continuar.",
                              "Identifique a origem e compare com uma modalidade mais barata.", now["juros"]))
    for slug, amount in sorted(now.items(), key=lambda item: -item[1]):
        if slug not in FIXED | DEBT and slug not in {"outros", *UNCATEGORIZED.values()} and amount * 100 >= spent * 25 and spent >= 20_000:
            result.append(finding("concentration", "medium", f"Muito gasto concentrado em {LABELS[slug]}",
                                  f"{percent(amount, spent)}% das despesas dos últimos 30 dias.",
                                  "Defina um limite mensal para essa categoria.", amount))
    for slug, amount in now.items():
        average = past.get(slug, 0) // 2
        if average and amount - average >= 10_000 and amount * 100 >= average * 130 and slug not in UNCATEGORIZED.values():
            result.append(finding("growth", "medium", f"{LABELS.get(slug, slug)} subiu",
                                  f"Alta de {percent(amount - average, average)}% sobre a média dos dois meses anteriores.",
                                  "Veja se foi algo pontual ou um novo hábito.", amount - average))
    subscriptions = now.get("streaming", 0) + now.get("servicos_digitais", 0)
    if subscriptions >= 5_000:
        result.append(finding("subscriptions", "low", "Revise suas assinaturas",
                              "Streaming e serviços digitais dos últimos 30 dias, somados.",
                              "Mantenha as que usou neste mês e alterne as outras.", subscriptions))
    vague = sum(now.get(slug, 0) for slug in ("outros", UNCATEGORIZED["expense"]))
    if vague * 100 >= spent * 20:
        result.append(finding("unclassified", "info", "Parte dos gastos está sem categoria",
                              f"{percent(vague, spent)}% das despesas não permitem uma análise melhor.",
                              "Classifique esses lançamentos no Diário.", vague))
    reserve = reserve_total(db, uid, as_of)
    monthly = (spent + sum(past.values())) // 3
    if reserve < 3 * monthly:
        result.append(finding("reserve", "low", "Reserva abaixo de três meses de gastos",
                              "Referência comum para emergências, calculada pela sua média de despesas.",
                              "Separe um valor pequeno e fixo logo depois de receber.", 3 * monthly - reserve))
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    return {"start": recent["start"], "end": recent["end"], "expense_cents": spent, "income_cents": income,
            "findings": sorted(result, key=lambda f: order[f["severity"]])[:12]}


def installment(balance, rate, months):
    """Fixed installment (Price). Rates are monthly fractions."""
    if rate == 0:
        return Decimal(balance) / months
    growth = (1 + rate) ** months
    return Decimal(balance) * rate * growth / (growth - 1)


def compare_credit(balance_cents, monthly_percent, months, employment=None):
    """Same balance and term, current rate against the average of each modality."""
    rate = Decimal(str(monthly_percent)) / 100
    current = int(installment(balance_cents, rate, months).to_integral_value())
    options = []
    for key in dict.fromkeys(filter(None, [PAYROLL.get(employment or ""), "personal"])):
        reference = Decimal(str(RATES["monthly_percent"][key]))
        payment = int(installment(balance_cents, reference / 100, months).to_integral_value())
        options.append({
            "modality": key, "label": RATES["labels"][key], "average_monthly_percent": float(reference),
            "installment_cents": payment, "monthly_difference_cents": current - payment,
            "total_difference_cents": (current - payment) * months, "cheaper": payment < current,
        })
    return {
        "current_installment_cents": current, "current_total_cents": current * months, "options": options,
        "eligible_payroll": employment in PAYROLL, "reference": RATES["reference"], "source": RATES["source"],
        "notice": RATES["notice"] + " IOF, tarifas, seguros e multa podem mudar o resultado: compare sempre o CET.",
    }
