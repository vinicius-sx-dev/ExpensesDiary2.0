"""The LLM can choose tone, but cannot alter the mathematical result."""

import json
import re

from app.ai_client import AIError, complete, configured


def anonymous_payload(pattern, result):
    # Construct an allowlist; never remove keys from a rich user/price/goal object.
    return {
        "category": pattern["strategy"],
        "context": "optional_spending_alternative",
        "per_occurrence_cents": result["per_occurrence_cents"],
        "monthly_savings_cents": result["monthly_savings_cents"],
        "days_earlier": result["days_earlier"],
    }


SYSTEM = (
    "Escreva uma frase curta em português, empática e sem julgamento, convidando a considerar a alternativa. Não dê conselhos adicionais, não prometa resultados e não escreva números, preços, datas ou cálculos: o aplicativo mostra os cálculos separadamente. Retorne apenas JSON com a chave message."
)


def safe_message(content):
    data = json.loads(content)
    message = data["message"]
    if (
        set(data) != {"message"}
        or not isinstance(message, str)
        or not 10 <= len(message) <= 300
        or re.search(r"[\d<>]|https?://|R\$", message)
    ):
        raise ValueError()
    return message


def humanize(pattern, result):
    fallback = "Uma pequena mudança pode ajudar sua meta. Veja os cálculos e escolha o que cabe na sua rotina."
    if not configured() or result.get("status") != "ready":
        return fallback
    try:
        return complete(SYSTEM, json.dumps(anonymous_payload(pattern, result)), safe_message,
                        temperature=0.2, max_tokens=400, timeout=12)
    except AIError:
        return fallback
