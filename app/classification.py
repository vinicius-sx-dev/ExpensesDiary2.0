"""Private suggestions learned only from explicit user classifications."""
from sqlalchemy import select

from app.categories import EXPENSE_CATEGORIES, INCOME_CATEGORIES, UNCATEGORIZED
from app.learning_keys import merchant_digest, merchant_key
from app.merchant_text import known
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
        _, hint = known(merchant)
        if hint:
            return {"category": hint, "classification_source": "hint"}
    return {"category": fallback, "classification_source": "unclassified"}
