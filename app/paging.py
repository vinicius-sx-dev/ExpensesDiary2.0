"""Signed continuation keys bound to owner, filters and resource."""

import base64
import hmac
import json
from datetime import date

from fastapi import HTTPException
from sqlalchemy import and_, or_

from app.quotas import digest


def encode(scope, position):
    data = json.dumps([1, scope, position], default=str, separators=(",", ":"))
    body = base64.urlsafe_b64encode(position.encode()).decode().rstrip("=")
    return body + "." + digest("cursor:" + data)


def decode(scope, token):
    try:
        body, _ = token.split(".")
        position = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode()
        if not hmac.compare_digest(encode(scope, position), token):
            raise ValueError
        return position
    except (ValueError, TypeError, UnicodeError):
        raise HTTPException(422, "Cursor inválido.") from None


def page(db, model, scope, query, day, limit, cursor, serialize):
    if cursor:
        raw, number = decode(scope, cursor).split(":")
        last = date.fromisoformat(raw)
        query = query.where(or_(day < last, and_(day == last, model.id < int(number))))
    rows = db.scalars(query.order_by(day.desc(), model.id.desc()).limit(limit + 1)).all()
    token = None
    if len(rows) > limit:
        row = rows[limit - 1]
        token = encode(scope, f"{getattr(row, day.key)}:{row.id}")
    return {"items": [serialize(r) for r in rows[:limit]], "next_cursor": token}
