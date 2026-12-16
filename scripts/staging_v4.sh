#!/usr/bin/env bash
# Disposable loopback server. Use mysql_config_editor / client option file for non-root login.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${DATABASE_URL:?}" "${RESTORE_DATABASE_URL:?}" "${REDIS_URL:?}"
export PYTHONPATH=. ENVIRONMENT=test RATE_BACKEND=redis STATEMENT_OCR_ENABLED=true
export METRICS_TOKEN=$(openssl rand -hex 32)
tmp=$(mktemp -d)
pids=()
trap 'for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done; rm -rf "$tmp"' EXIT
python - <<'PY'
import os
from sqlalchemy import create_engine,inspect
a,b=[create_engine(os.environ[k]) for k in ("DATABASE_URL","RESTORE_DATABASE_URL")]
assert a.url.database!=b.url.database and a.url.port==b.url.port
for db in (a,b):
    if db.url.host!="127.0.0.1" or not db.url.database.endswith("_test") or inspect(db).get_table_names():
        raise SystemExit("Two empty, distinct loopback _test databases required.")
assert os.environ["REDIS_URL"].startswith("redis://127.0.0.1:")
PY
python tests/integration/upgrade_fixture.py
python -m app.reconcile --repair
python -m app.reconcile
export STATEMENT_IDENTITY_KEY="$STATEMENT_ENCRYPTION_KEY" STATEMENT_PREVIOUS_KEYS="[\"$STATEMENT_ENCRYPTION_KEY\"]"
export STATEMENT_ENCRYPTION_KEY=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
export STATEMENT_KEY_ID=v2
python -m app.rotate --apply
unset STATEMENT_PREVIOUS_KEYS
python -m app.rotate
python - <<'PY'
from app.db import SessionLocal
from app.models import Entry
from sqlalchemy import select
from app.learning_keys import evidence_key
with SessionLocal() as db:
    row=db.scalar(select(Entry))
    assert row.merchant_evidence==evidence_key(row.user_id,row.context)
print("rotation verified")
PY
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log &
pids+=($!)
python -m app.statement_job_worker &
pids+=($!)
for _ in {1..40}; do
    if curl --noproxy '*' -fsS http://127.0.0.1:8000/health/worker >/dev/null 2>&1; then break; fi
    sleep .5
done
python - <<'PY'
import httpx,os
with httpx.Client(base_url="http://127.0.0.1:8000",trust_env=False) as c:
    for route in ["health","health/live","health/ready","health/worker"]:
        r=c.get("/"+route)
        print(route,r.status_code,r.text)
        assert r.status_code==200 and r.headers["x-request-id"]
    assert c.get("/internal/metrics").status_code==404
    assert c.get("/entries").status_code in (401,403)
    r=c.get("/internal/metrics",headers={"Authorization":"Bearer "+os.environ["METRICS_TOKEN"]})
    assert r.status_code==200 and "ed_http_seconds_count" in r.text and "ed_workers 1.0" in r.text
    print(*[l for l in r.text.splitlines() if l.startswith(("ed_http_seconds_count","ed_workers ","ed_pool_checked_out "))],sep="\n")
PY
for pid in "${pids[@]}"; do kill "$pid"; wait "$pid" || true; done
pids=()
mysqlargs=(-h127.0.0.1 -P "${MYSQL_TCP_PORT:-3306}" -u "${MYSQL_USER:-root}")
time mysqldump "${mysqlargs[@]}" --no-tablespaces --single-transaction --hex-blob --set-gtid-purged=OFF "${DATABASE_URL##*/}" >"$tmp/backup.sql"
python - <<'PY'
from app.db import SessionLocal
from app.models import User
from app.identity_changes import erase
from sqlalchemy import select
with SessionLocal.begin() as db:
    erase(db,db.scalars(select(User.id).with_for_update()).one())
PY
python scripts/erasure_journal.py export "$tmp/journal"
time mysql "${mysqlargs[@]}" "${RESTORE_DATABASE_URL##*/}" <"$tmp/backup.sql"
export DATABASE_URL=$RESTORE_DATABASE_URL
python -m app.reconcile
python scripts/erasure_journal.py plan "$tmp/journal"
python scripts/erasure_journal.py apply "$tmp/journal"
python scripts/erasure_journal.py apply "$tmp/journal"
python - <<'PY'
from app.db import SessionLocal
from app.models import Entry,User,Erasure
from sqlalchemy import select
with SessionLocal() as db:
    assert db.scalar(select(User.id)) is None and db.scalar(select(Entry.id)) is None
    assert db.scalar(select(Erasure.marker))
print("restored database checked after deletion replay")
PY
