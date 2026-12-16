#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
schema=$(mktemp --suffix=.json)
trap 'rm -f "$schema"' EXIT
ENVIRONMENT=test DATABASE_URL=sqlite:///schema.db JWT_SECRET="$(openssl rand -hex 32)" python -c 'import json; from app.main import app; print(json.dumps(app.openapi(),sort_keys=True))' >"$schema"
tools/contracts/node_modules/.bin/openapi-typescript "$schema" -o mobile/src/lib/generated/api.ts
