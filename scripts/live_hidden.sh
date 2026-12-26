#!/usr/bin/env bash
# The features that are switched off today (payments, escrow, lookthenpay, ideamarket, ipregistry, cleantitle, seal,
# ledger, settleit, tickles, business, surveys), walked in a real browser against a REAL Agora API and worker on a fresh
# Postgres database: web/e2e/hidden-features.live.mjs. Everything is local and thrown away afterwards. Money, chat, feed
# and AI run on the code's own development stand-ins; developer sign-in is on. No account, key or outside service is used.
#
#   scripts/live_hidden.sh [all]     fresh database, API, worker, web build, walk, clean up (exit code = failed steps)
#   scripts/live_hidden.sh up        start everything and leave it running (web 4104, API 8104)
#   scripts/live_hidden.sh e2e       walk against what `up` started
#   scripts/live_hidden.sh reset     fresh database for the running stack (each walk needs one)
#   scripts/live_hidden.sh web       build and restart only the web app
#   scripts/live_hidden.sh down      stop it and drop the database
# Settings (environment):
#   LIVE_HIDDEN_PG_URL    an existing Postgres 16 + pgvector server (superuser), WITHOUT a database part, e.g.
#                         postgresql+psycopg://postgres:pg@localhost:5432 . Unset (default): an own throwaway container
#                         on LIVE_HIDDEN_PG_PORT (55444), as scripts/ci_local.sh does.
#   LIVE_HIDDEN_DB        database it drops, creates and drops again (live_t)
#   LIVE_HIDDEN_API_PORT / LIVE_HIDDEN_WEB_PORT   8104 / 4104
#   LIVE_HIDDEN_STATE     logs, pids, screenshots (/tmp/agora-live-hidden)
#   LIVE_HIDDEN_SEALED    1 = Look Then Pay checks files in a sealed container (needs Docker), 0 = the in-process
#                         stand-in; default: 1 when a Docker daemon answers
#   LIVE_HIDDEN_WEB_DEV   1 = `next dev` (hot reload while fixing) instead of a build
#   LIVE_HIDDEN_ONLY      comma separated features to walk (default: all of them)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SVC="$ROOT/services"
PY="${CI_PY:-$SVC/.venv/bin}"
STATE="${LIVE_HIDDEN_STATE:-/tmp/agora-live-hidden}"
DB="${LIVE_HIDDEN_DB:-live_t}"
API_PORT="${LIVE_HIDDEN_API_PORT:-8104}" WEB_PORT="${LIVE_HIDDEN_WEB_PORT:-4104}"
API="http://localhost:$API_PORT" WEB="http://localhost:$WEB_PORT"
PG_URL="${LIVE_HIDDEN_PG_URL:-}"
PG_CONTAINER="agora-live-hidden-pg"
PG_PORT="${LIVE_HIDDEN_PG_PORT:-55444}"
[ -n "$PG_URL" ] || PG_URL="postgresql+psycopg://postgres:pg@localhost:$PG_PORT"
case "$DB" in *[!a-z0-9_]*|"") echo "LIVE_HIDDEN_DB: only a-z, 0-9 and _" >&2; exit 2 ;; esac
mkdir -p "$STATE"

env_api() {  # what the API, the worker and the helper run with
  export PYTHONPATH="$SVC" AGORA_ENV=dev AGORA_ROLE=api AGORA_DEV_AUTH=true
  export AGORA_DATABASE_URL="$PG_URL/$DB" AGORA_PUBLIC_BASE_URL="$API" AGORA_CORS_ORIGINS="$WEB"
  export AGORA_FEATURES_ENABLED=all AGORA_PAYMENTS_ACTIVATED=1
  for f in LOOKTHENPAY IDEAMARKET IP_TITLES CLEANTITLE SETTLEIT_PUBLISH FOLKLORE GRANTSHELF LABREFS RULEBOOKS HUMANHAND IFWEVANISH \
    COOPMODEL BLINDVALIDATION JOURNALS OUTSIDE_TESTERS; do export "AGORA_FLAG_$f=1"; done
  export AGORA_SEAL_SANDBOX_TIMESTAMP=1  # a practice timestamp made on this machine
  # every member comes from one address, and a browser walk opens pages faster than a person
  export AGORA_ANON_RATE_LIMIT_PER_MINUTE=0 AGORA_IP_RATE_LIMIT_PER_MINUTE=0 AGORA_USER_RATE_LIMIT_PER_MINUTE=0
  export AGORA_LTP_HELD_DIR="$STATE/held" AGORA_NEUTRALGROUND_WORK_DIR="$STATE/ground" AGORA_KEY_DIR="$STATE/keys"
  if sealed; then export AGORA_LTP_GROUND=sealed AGORA_NEUTRALGROUND_PROVIDER=container; else export AGORA_LTP_GROUND=fake; fi
}
sealed() {
  case "${LIVE_HIDDEN_SEALED:-auto}" in 1) return 0 ;; 0) return 1 ;; esac
  docker info >/dev/null 2>&1
}
dsn() { echo "${PG_URL/postgresql+psycopg:/postgresql:}/$1"; }
pg_ready() { "$PY/python" -c "import psycopg,sys; psycopg.connect(sys.argv[1], connect_timeout=3).close()" "$(dsn postgres)" >/dev/null 2>&1; }

ensure_pg() {
  if [ -n "${LIVE_HIDDEN_PG_URL:-}" ]; then
    pg_ready || { echo "no Postgres at the address in LIVE_HIDDEN_PG_URL" >&2; return 1; }
    return 0
  fi
  local image  # the same pinned image as the CI jobs
  image="$(sed -n 's/^PG_IMAGE="\(.*\)"$/\1/p' "$ROOT/scripts/ci_local.sh")"
  docker rm -f "$PG_CONTAINER" >/dev/null 2>&1 || true
  docker run -d --name "$PG_CONTAINER" --tmpfs /var/lib/postgresql/data:rw,size=1g -e POSTGRES_PASSWORD=pg \
    -p "127.0.0.1:$PG_PORT:5432" "$image" -c fsync=off -c synchronous_commit=off -c full_page_writes=off >/dev/null
  for _ in $(seq 1 60); do pg_ready && sleep 2 && pg_ready && return 0; sleep 1; done
  echo "Postgres did not come up" >&2; return 1
}

database() {  # $1 = create | drop
  "$PY/python" - "$(dsn postgres)" "$(dsn "$DB")" "$DB" "$1" <<'PY'
import sys, psycopg
admin, target, name, what = sys.argv[1:]
with psycopg.connect(admin, autocommit=True) as c:
    c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    if what == "create":
        c.execute(f'CREATE DATABASE "{name}"')
if what == "create":
    with psycopg.connect(target, autocommit=True) as c:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
PY
}

wait_url() {  # wait_url <url> <log>
  for _ in $(seq 1 90); do curl -sf -o /dev/null "$1" && return 0; sleep 1; done
  echo "ERROR: $1 did not answer; last lines of $2:" >&2; tail -n 30 "$2" >&2; return 1
}

stop_one() {  # $1 = web | api | worker, by the pid this script wrote; KILL when it does not end in 5 s (open connections)
  local pid
  [ -f "$STATE/$1.pid" ] || return 0
  pid="$(cat "$STATE/$1.pid")"; rm -f "$STATE/$1.pid"
  kill "$pid" 2>/dev/null || return 0
  for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || return 0; sleep 0.5; done
  kill -9 "$pid" 2>/dev/null || true
}
stop() {
  stop_one web; stop_one worker; stop_one api
  local port  # never answer for somebody else's server on these ports
  for port in "$WEB_PORT" "$API_PORT"; do
    if curl -s -o /dev/null -m 2 "http://localhost:$port/"; then echo "port $port is in use by another program" >&2; return 1; fi
  done
}

# 8>&-: a caller may hold a lock on that descriptor (one heavy command at a time); the servers must not keep it.
up() {
  stop
  ensure_pg
  backend
  web_up
  echo "web $WEB  api $API  database $DB  logs $STATE (developer sign-in: any id, e.g. u_ada)"
}

backend() {  # a fresh database with the API and the worker on it
  rm -rf "$STATE/held" "$STATE/ground" "$STATE/keys"
  mkdir -p "$STATE/keys"; chmod 700 "$STATE/keys"
  database create
  env_api
  (cd "$SVC" && "$PY/alembic" upgrade head >"$STATE/migrate.log" 2>&1) || { tail -n 30 "$STATE/migrate.log" >&2; return 1; }
  (cd "$SVC" && exec nohup "$PY/uvicorn" agora.main:app --host 127.0.0.1 --port "$API_PORT" >"$STATE/api.log" 2>&1 8>&-) &
  echo $! >"$STATE/api.pid"
  wait_url "$API/healthz" "$STATE/api.log"
  (cd "$SVC" && exec nohup "$PY/python" -m agora.worker --poll 5 >"$STATE/worker.log" 2>&1 8>&-) &
  echo $! >"$STATE/worker.pid"
}

web_up() {
  export NEXT_PUBLIC_API_URL="$API" NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_DEV_AUTH=1 NEXT_TELEMETRY_DISABLED=1
  cd "$ROOT/web"
  node scripts/check-node.mjs
  [ -d node_modules ] || npm ci --no-audit --no-fund >"$STATE/npm.log" 2>&1
  if [ "${LIVE_HIDDEN_WEB_DEV:-0}" = 1 ]; then
    (exec nohup node node_modules/next/dist/bin/next dev -p "$WEB_PORT" >"$STATE/web.log" 2>&1 8>&-) &
  else
    npx next build >"$STATE/build.log" 2>&1 || { tail -n 30 "$STATE/build.log" >&2; return 1; }
    (exec nohup node node_modules/next/dist/bin/next start -p "$WEB_PORT" >"$STATE/web.log" 2>&1 8>&-) &
  fi
  echo $! >"$STATE/web.pid"
  wait_url "$WEB/signin" "$STATE/web.log"
}

e2e() {
  env_api
  mkdir -p "$STATE/shots"
  NODE_PATH="${NODE_PATH:-$(npm root -g)}" AGORA_LIVE_WEB_URL="$WEB" AGORA_LIVE_API_URL="$API" \
    AGORA_LIVE_WEB_SHOTS="$STATE/shots" LIVE_HIDDEN_PY="$PY/python" LIVE_HIDDEN_HELPER="$ROOT/scripts/live_hidden_helper.py" \
    node "$ROOT/web/e2e/hidden-features.live.mjs"
}

down() {
  stop || true
  if [ -n "${LIVE_HIDDEN_PG_URL:-}" ]; then
    if pg_ready; then database drop; fi
  else
    docker rm -f "$PG_CONTAINER" >/dev/null 2>&1 || true
  fi
  rm -rf "$STATE/held" "$STATE/ground" "$STATE/keys"
}

case "${1:-all}" in
  up) up ;;
  e2e) e2e ;;
  down) down ;;
  reset) stop_one worker; stop_one api; backend ;;
  web) stop_one web; web_up ;;
  all) trap down EXIT; trap 'exit 130' INT TERM; up; e2e ;;
  *) echo "usage: $0 [all|up|reset|web|e2e|down]" >&2; exit 2 ;;
esac
