"""Private suggestions learned only from explicit user classifications."""
import re
from app.learning_keys import merchant_digest, merchant_key

from sqlalchemy import select

from app.categories import EXPENSE_CATEGORIES, INCOME_CATEGORIES, UNCATEGORIZED
from app.models import Entry


def learned_categories(db, uid, candidates):
    keys = {merchant_key((row.get("context") or {}).get("merchant")) for row in candidates}
    digests = {merchant_digest(uid, key): key for key in keys if key}
    result = {}
    # Bound SQL parameters, including on SQLite installations with a 999-variable limit.
    values = list(digests)
    for start in range(0, len(values), 500):
        labels = db.execute(select(Entry.merchant_evidence, Entry.kind, Entry.category).where(
            Entry.user_id == uid, Entry.merchant_evidence.in_(values[start:start + 500]),
            Entry.category.not_in(UNCATEGORIZED.values())
        ).distinct())
        for digest, kind, category in labels:
            key = (kind, digests[digest])
            result[key] = category if key not in result else None
    return result


def suggest(row, learned):
    kind = row["kind"]
    fallback = "outros" if kind == "expense" else "outras_receitas"
    merchant = merchant_key((row.get("context") or {}).get("merchant"))
    category = learned.get((kind, merchant))
    allowed = EXPENSE_CATEGORIES if kind == "expense" else INCOME_CATEGORIES
    if (kind, merchant) in learned and category is None:
        return {"category": fallback, "classification_source": "conflict"}
    if category in allowed:
        return {"category": category, "classification_source": "history"}
    if kind == "expense" and merchant:
        hints = {
            "mercado": r"\b(supermercado|supermercados|mercearia)\b",
            "padaria": r"\b(padaria|panificadora)\b",
            "restaurante": r"\b(restaurante|pizzaria|lanchonete)\b",
            "medicamentos": r"\b(farmacia|farmácia|drogaria)\b",
        }
        matches = [c for c, pattern in hints.items() if re.search(pattern, merchant)]
        if len(matches) == 1:
            return {"category": matches[0], "classification_source": "hint"}
    return {"category": fallback, "classification_source": "unclassified"}
