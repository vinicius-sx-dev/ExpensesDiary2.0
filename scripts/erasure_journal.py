"""Offline only. Store exports outside the backup being restored."""

import argparse, json, hmac, time
from sqlalchemy import select
from app.db import SessionLocal
from app.identity_changes import marker, erase
from app.models import User, Erasure
from app.quotas import digest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["export", "plan", "apply"])
    parser.add_argument("path")
    args = parser.parse_args()
    if args.operation == "export":
        with SessionLocal() as db:
            records = sorted(db.scalars(select(Erasure.marker)))
        body = json.dumps({"issued": int(time.time()), "markers": records}, sort_keys=True)
        with open(args.path, "x") as out:
            json.dump({"body": body, "signature": digest("journal:" + body)}, out)
        print("markers", len(records))
        return
    with open(args.path) as f:
        data = json.load(f)
    if not hmac.compare_digest(data["signature"], digest("journal:" + data["body"])):
        raise RuntimeError("Invalid journal")
    revoked = set(json.loads(data["body"])["markers"])
    with SessionLocal.begin() as db:
        targets = [
            uid
            for uid in db.scalars(select(User.id).order_by(User.id).with_for_update())
            if marker(uid) in revoked
        ]
        print("matched", len(targets))
        if args.operation == "apply":
            for uid in targets:
                erase(db, uid)
            for key in revoked:
                if db.get(Erasure, key) is None:
                    db.add(Erasure(marker=key, occurred_at=int(time.time())))


if __name__ == "__main__":
    main()
