"""Append before-images in the caller's transaction. No data goes to application logs."""

import time

from app.crypto import seal, unseal
from app.models import Revision


def remember(db, uid, entity, record_id, action, values):
    timestamp = int(time.time())
    binding = f"{entity}:{record_id}:{action}:{timestamp}"
    db.add(
        Revision(
            user_id=uid,
            entity=entity,
            record_id=record_id,
            action=action,
            occurred_at=timestamp,
            protected_data=seal(values, uid, "revision", binding),
        )
    )


def unpack(row):
    binding = f"{row.entity}:{row.record_id}:{row.action}:{row.occurred_at}"
    return unseal(row.protected_data, row.user_id, "revision", binding)
