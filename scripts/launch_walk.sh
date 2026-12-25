#!/usr/bin/env bash
# The gate before every release: the launch product exactly as members get it (AGORA_FEATURES_ENABLED=launch, invite-only,
# no developer sign-in), walked in Chromium by six people on desktop and phone width against the REAL API on a fresh
# Postgres and a production build of the web app: web/e2e/launch.live.mjs. The sign-in server, the chat and feed engines
# and the mail relay are stand-ins (web/e2e/launch/server.py). Everything is local and thrown away afterwards.
#
#   scripts/launch_walk.sh [all]   fresh database, API, web build, walk, clean up (exit code = failed steps); under 8 minutes
#   scripts/launch_walk.sh up      start everything and leave it running
#   scripts/launch_walk.sh e2e     walk against what `up` started (needs a fresh database: `reset` between two walks)
#   scripts/launch_walk.sh reset   fresh database and API, the web app stays
#   scripts/launch_walk.sh web     build and restart only the web app
#   scripts/launch_walk.sh down    stop it and remove the database
# Settings (environment):
#   LAUNCH_WALK_PG_URL    an existing Postgres 16 + pgvector server (superuser), without a database part, e.g.
#                         postgresql+psycopg://postgres:pg@localhost:5432 . Unset: an own throwaway container.
#   LAUNCH_WALK_PORT      first of four free ports: API, stand-ins, web, Postgres (8130)
#   LAUNCH_WALK_STATE     logs, pids, screenshots (/tmp/agora-launch-walk)
#   LAUNCH_WALK_ONLY      comma separated parts to walk; the parts they build on run too (see launch.live.mjs)
#   LAUNCH_WALK_BUILD     0 = use the web build that is there; dev = `next dev` (hot reload while fixing)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SVC="$ROOT/services"
PY="${CI_PY:-$SVC/.venv/bin}"
STATE="${LAUNCH_WALK_STATE:-/tmp/agora-launch-walk}"
BASE="${LAUNCH_WALK_PORT:-8130}"
API_PORT=$BASE ENGINE_PORT=$((BASE + 1)) WEB_PORT=$((BASE + 2)) PG_PORT=$((BASE + 3))
API="http://localhost:$API_PORT" ENGINE="http://localhost:$ENGINE_PORT" WEB="http://localhost:$WEB_PORT"
DB="launch_walk_$BASE"
PG_CONTAINER="agora-launch-walk-pg-$BASE"
PG_URL="${LAUNCH_WALK_PG_URL:-postgresql+psycopg://postgres:pg@localhost:$PG_PORT}"
mkdir -p "$STATE"

env_api() {
  export PYTHONPATH="$SVC" AGORA_ENV=dev AGORA_ROLE=api AGORA_DEV_AUTH=false AGORA_FEATURES_ENABLED=launch
  unset AGORA_PAYMENTS_ACTIVATED AGORA_MIN_AGE AGORA_MEMBER_LIMIT
  export AGORA_DATABASE_URL="$PG_URL/$DB" AGORA_PUBLIC_BASE_URL="$API" AGORA_WEB_URL="$WEB" AGORA_CORS_ORIGINS="$WEB"
  export AGORA_OIDC_ISSUER="$ENGINE/realms/agora" AGORA_FEED_LINK_DONE_URL="$WEB/"
  export AGORA_ADMISSION_MODE=invite AGORA_WAITLIST_OPEN=true AGORA_TERMS_REQUIRED=1
  export AGORA_WAITLIST_SENDER_NAME="Agora test sender" AGORA_WAITLIST_SENDER_ADDRESS="1 Example Street, Testville, A1A 1A1"
  # everybody comes from one address, and a browser walk opens pages faster than people do
  export AGORA_ANON_RATE_LIMIT_PER_MINUTE=0 AGORA_IP_RATE_LIMIT_PER_MINUTE=0 AGORA_USER_RATE_LIMIT_PER_MINUTE=0
  export AGORA_WAITLIST_JOIN_PER_MINUTE=100
}
dsn() { echo "${PG_URL/postgresql+psycopg:/postgresql:}/$1"; }
pg_ready() { "$PY/python" -c "import psycopg,sys; psycopg.connect(sys.argv[1], connect_timeout=3).close()" "$(dsn postgres)" >/dev/null 2>&1; }

ensure_pg() {
  if pg_ready; then return 0; fi
  if [ -n "${LAUNCH_WALK_PG_URL:-}" ]; then echo "no Postgres at the address in LAUNCH_WALK_PG_URL" >&2; return 1; fi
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
  for _ in $(seq 1 120); do curl -sf -o /dev/null "$1" && return 0; sleep 1; done
  echo "ERROR: $1 did not answer; last lines of $2:" >&2; tail -n 30 "$2" >&2; return 1
}

stop_one() {  # $1 = web | api, by the pid this script wrote; KILL when it does not end in 5 s (open connections)
  local pid
  [ -f "$STATE/$1.pid" ] || return 0
  pid="$(cat "$STATE/$1.pid")"; rm -f "$STATE/$1.pid"
  kill "$pid" 2>/dev/null || return 0
  for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || return 0; sleep 0.5; done
  kill -9 "$pid" 2>/dev/null || true
}
free_port() {  # never answer for somebody else's server on these ports
  if curl -s -o /dev/null -m 2 "http://localhost:$1/"; then echo "port $1 is in use by another program" >&2; return 1; fi
}

# 8>&-: a caller may hold a lock on that descriptor (one heavy command at a time); the servers must not keep it.
backend() {
  stop_one api
  free_port "$API_PORT"; free_port "$ENGINE_PORT"
  database create
  env_api
  (cd "$SVC" && "$PY/alembic" upgrade head >"$STATE/migrate.log" 2>&1) || { tail -n 30 "$STATE/migrate.log" >&2; return 1; }
  (cd "$SVC" && exec nohup "$PY/python" "$ROOT/web/e2e/launch/server.py" --port "$API_PORT" --engine-port "$ENGINE_PORT" --web "$WEB" \
    >"$STATE/api.log" 2>&1 8>&-) &
  echo $! >"$STATE/api.pid"
  wait_url "$API/healthz" "$STATE/api.log"
}

web_up() {
  stop_one web
  free_port "$WEB_PORT"
  export NEXT_PUBLIC_API_URL="$API" NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_DEV_AUTH=0 NEXT_TELEMETRY_DISABLED=1
  export NEXT_PUBLIC_OIDC_ISSUER="$ENGINE/realms/agora" NEXT_PUBLIC_OIDC_CLIENT_ID=agora-web
  export NEXT_PUBLIC_CHAT_URL="$ENGINE/chat" NEXT_PUBLIC_SOCIAL_URL="$ENGINE"
  cd "$ROOT/web"
  node scripts/check-node.mjs
  [ -d node_modules ] || npm ci --no-audit --no-fund >"$STATE/npm.log" 2>&1
  local mode=start
  if [ "${LAUNCH_WALK_BUILD:-1}" = dev ]; then mode=dev
  elif [ "${LAUNCH_WALK_BUILD:-1}" != 0 ] || [ ! -f .next/BUILD_ID ]; then
    npx next build >"$STATE/build.log" 2>&1 || { tail -n 30 "$STATE/build.log" >&2; return 1; }
  fi
  (exec nohup node node_modules/next/dist/bin/next $mode -p "$WEB_PORT" >"$STATE/web.log" 2>&1 8>&-) &
  echo $! >"$STATE/web.pid"
  wait_url "$WEB/signin" "$STATE/web.log"
}

up() {
  ensure_pg
  backend
  web_up
  echo "web $WEB  api $API  stand-ins $ENGINE  logs $STATE"
}

e2e() {
  mkdir -p "$STATE/shots"
  NODE_PATH="${NODE_PATH:-$(npm root -g)}" AGORA_LIVE_WEB_URL="$WEB" AGORA_LIVE_API_URL="$API" AGORA_LIVE_ENGINE_URL="$ENGINE" \
    AGORA_LIVE_WEB_SHOTS="$STATE/shots" LAUNCH_WALK_ONLY="${LAUNCH_WALK_ONLY:-}" node "$ROOT/web/e2e/launch.live.mjs"
}

down() {
  stop_one web; stop_one api
  if [ -n "${LAUNCH_WALK_PG_URL:-}" ]; then
    if pg_ready; then database drop; fi
  else
    docker rm -f "$PG_CONTAINER" >/dev/null 2>&1 || true
  fi
}

case "${1:-all}" in
  up) up ;;
  e2e) e2e ;;
  down) down ;;
  reset) ensure_pg; backend ;;
  web) web_up ;;
  all) trap down EXIT; trap 'exit 130' INT TERM; up; e2e ;;
  *) echo "usage: $0 [all|up|reset|web|e2e|down]" >&2; exit 2 ;;
esac
