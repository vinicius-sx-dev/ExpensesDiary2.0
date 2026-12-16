"""Run under maintenance, one transaction per owner."""

import argparse

from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.projection import rebuild


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--user", type=int)
    args = parser.parse_args()
    count = cursor = 0
    while True:
        with SessionLocal() as db:
            ids = db.scalars(
                select(User.id).where(User.id > cursor).order_by(User.id).limit(100)
            ).all()
        if args.user is not None:
            ids = [args.user]
        if not ids:
            break
        for uid in ids:
            with SessionLocal.begin() as db:
                rebuild(db, uid, verify=not args.repair)
            count += 1
        if args.user is not None:
            break
        cursor = ids[-1]
    print("wallets verified", count)


if __name__ == "__main__":
    run()
