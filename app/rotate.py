"""Offline envelope rotation. Never change identity keys during a data-key rotation."""

import argparse

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import LargeBinary, select, update

from app import models  # noqa: F401
from app.config import settings
from app.crypto import cipher
from app.db import Base, SessionLocal


def run(apply=False):
    ring = cipher()
    primary = Fernet(settings.statement_encryption_key.encode())
    pending = 0
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if not isinstance(column.type, LargeBinary):
                continue
            (key,) = table.primary_key.columns
            last = None
            while True:
                with SessionLocal.begin() as db:
                    query = select(key, column).where(column.is_not(None)).order_by(key).limit(100)
                    if last is not None:
                        query = query.where(key > last)
                    rows = db.execute(query.with_for_update()).all()
                    if not rows:
                        break
                    for last, token in rows:
                        if not token and column.name == "payload":
                            continue
                        try:
                            primary.decrypt(token)
                        except InvalidToken:
                            plaintext = ring.decrypt(token)
                            rotated = ring.rotate(token)
                            if primary.decrypt(rotated) != plaintext:
                                raise RuntimeError("Rotation verification failed")
                            pending += 1
                            if apply:
                                db.execute(
                                    update(table).where(key == last).values({column: rotated})
                                )
    return pending


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    apply = parser.parse_args().apply
    count = run(apply)
    print("rotated" if apply else "pending", count)
    raise SystemExit(int(bool(run() if apply else count)))
