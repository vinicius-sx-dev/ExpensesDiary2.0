"""Run beside the API: python -m app.openfinance.worker [--once].

The API already syncs right after a connection or webhook. This worker retries failures,
refreshes idle connections and finishes pending revocations.
"""

import argparse
import logging
import time

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import PluggyEvent, PluggyItem
from app.openfinance.client import configured
from app.openfinance.sync import revoke_pending, sync_item

logger = logging.getLogger("expenses_diary.openfinance")
REFRESH = 8 * 3600


def run_once():
    if not configured():
        return 0
    now = int(time.time())
    with SessionLocal() as db:
        db.execute(delete(PluggyEvent).where(PluggyEvent.received_at < now - 30 * 86400))
        db.commit()
        ids = db.scalars(select(PluggyItem.id).where(
            PluggyItem.lease_until <= now, PluggyItem.status.not_in(("DELETED",)),
            ((PluggyItem.requested_at > 0) & (PluggyItem.requested_at <= now))
            | ((PluggyItem.requested_at == 0) & (PluggyItem.synced_at < now - REFRESH) & (PluggyItem.failures == 0)),
        ).order_by(PluggyItem.synced_at).limit(50)).all()
    for item_id in ids:
        sync_item(item_id)
    revoke_pending()
    return len(ids)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    once = parser.parse_args().once
    while True:
        try:
            run_once()
        except SQLAlchemyError as exc:
            logger.warning("Open Finance worker database error type=%s", type(exc).__name__)
            if once:
                raise SystemExit(1) from None
        if once:
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
