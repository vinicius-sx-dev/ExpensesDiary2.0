#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
python_bin=${MVP_E2E_PYTHON:-python}
export DATABASE_URL=${TEST_DATABASE_URL:?Provide an empty disposable loopback MySQL database ending in _test}
export ENVIRONMENT=test
export REGISTRATION_ENABLED=true
export JWT_SECRET=testing-only-single-e2e-fixture-password
export STATEMENT_ENCRYPTION_KEY=$("$python_bin" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
"$python_bin" - <<'PY'
from sqlalchemy import inspect
from app.db import engine
url = engine.url
if (url.drivername != "mysql+pymysql" or url.host != "127.0.0.1"
        or not url.database or not url.database.endswith("_test") or inspect(engine).get_table_names()):
    raise SystemExit("Use an empty local MySQL _test database.")
PY
"$python_bin" -m alembic upgrade head
fixture=$(mktemp -d)
worker_a=
worker_b=
smtp_pid=
api_pid=
cleanup() {
  for pid in "$worker_a" "$worker_b"; do if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi; done
  if [[ -n "$smtp_pid" ]]; then kill "$smtp_pid" 2>/dev/null || true; fi
  if [[ -n "$api_pid" ]]; then kill "$api_pid" 2>/dev/null || true; fi
  rm -rf "$fixture"
}
trap cleanup EXIT
export MVP_E2E_CERT="$fixture/cert.pem" MVP_E2E_KEY="$fixture/key.pem" MVP_E2E_MAILBOX="$fixture/otp"
openssl req -x509 -nodes -days 1 -newkey rsa:2048 -keyout "$MVP_E2E_KEY" -out "$MVP_E2E_CERT" \
  -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1 >/dev/null 2>&1
export MVP_E2E_SPKI=$(openssl x509 -in "$MVP_E2E_CERT" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64)
export SSL_CERT_FILE="$MVP_E2E_CERT"
export SMTP_HOST=127.0.0.1 SMTP_PORT=2526 SMTP_FROM=fixture@example.com
export CORS_ORIGINS='["http://127.0.0.1:8081"]'
"$python_bin" tests/integration/smtp_fixture.py &
smtp_pid=$!
"$python_bin" -m uvicorn app.main:app --host 127.0.0.1 --port 8444 --ssl-keyfile "$MVP_E2E_KEY" --ssl-certfile "$MVP_E2E_CERT" --no-access-log &
api_pid=$!
for _ in {1..30}; do
  if curl -fsS --cacert "$MVP_E2E_CERT" https://127.0.0.1:8444/health >/dev/null 2>&1; then break; fi
  sleep .3
done
curl -fsS --cacert "$MVP_E2E_CERT" https://127.0.0.1:8444/health >/dev/null
if [[ ${V4_RACES_ONLY:-0} == 1 ]]; then
  "$python_bin" -m app.statement_job_worker &
  worker_a=$!
  "$python_bin" -m app.statement_job_worker &
  worker_b=$!
  PYTHONPATH=. "$python_bin" -u tests/integration/races_v4.py
  exit
fi
cd mobile
EXPO_PUBLIC_API_URL=https://127.0.0.1:8444 npx expo export --platform web --output-dir dist-e2e
npx playwright test --config playwright.e2e.config.ts
