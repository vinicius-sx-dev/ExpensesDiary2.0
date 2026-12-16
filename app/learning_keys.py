"""Per-user blind index for merchant labels explicitly supplied by the owner."""
import hashlib
import hmac
import unicodedata

from app.config import settings


def merchant_key(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def merchant_digest(uid, merchant):
    message = f"merchant-v1:{uid}:{merchant}".encode()
    return hmac.new((settings.statement_identity_key or settings.statement_encryption_key).encode(), message, hashlib.sha256).hexdigest()


def evidence_key(uid, context):
    source = context.get("source")
    if source != "manual" and not (source == "statement" and context.get("classification_reviewed") is True):
        return None
    key = merchant_key(context.get("merchant"))
    return merchant_digest(uid, key) if key else None
