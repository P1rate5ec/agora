#!/usr/bin/env bash
# One feature alone, the way it is released: the launch core, that module and what it requires, on the real API (local
# stand-ins, developer sign-in, a throwaway Postgres) and a production build of the web app. Part of the weekly
# checklist (docs/RELEASE.md): run it for the module before you switch it on.
#   scripts/feature_alone.sh <module> [<module>...]    e.g. scripts/feature_alone.sh missingpiece
#   scripts/feature_alone.sh all                       every switched-off module (hours)
#   scripts/feature_alone.sh launch                    the launch core with nothing else on
# Exit code: number of modules with faults. Logs, screenshots and results/<module>.json are in ALONE_STATE.
# Settings (environment):
#   ALONE_API_PORT / ALONE_WEB_PORT / ALONE_PG_PORT   20510 / 20520 / 20590 (the API also uses the next two ports)
#   ALONE_PG_URL       an existing Postgres 16 + pgvector server without a database part (default: a throwaway container)
#   ALONE_STATE        /tmp/agora-alone          ALONE_REBUILD=1   build the web app again even if nothing changed
#   ALONE_PARTS        empty,walk,off            ALONE_WALK_WIDTH  desktop | phone (features with a discovery walk)
#   ALONE_CONTAINERS   1 = sealed rooms run in real containers, 0 = the practice room; default: 1 when Docker has
#                      python:3.12-alpine (docker pull python:3.12-alpine), which Referee, Score and Traveling Analysis need
#   ALONE_KEEP=1       leave the database server running for the next run
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=lib/portable.sh
. "$ROOT/scripts/lib/portable.sh"
[ $# -gt 0 ] || { sed -n '2,18p' "$0" | cut -c3-; exit 2; }
SVC="$ROOT/services"
PY="${CI_PY:-$SVC/.venv/bin}/python"
API_PORT="${ALONE_API_PORT:-20510}" WEB_PORT="${ALONE_WEB_PORT:-20520}" PG_PORT="${ALONE_PG_PORT:-20590}"
STATE="${ALONE_STATE:-/tmp/agora-alone}"
PG_CONTAINER="agora-alone-pg-$PG_PORT"
PG="${ALONE_PG_URL:-postgresql+psycopg://postgres:pg@localhost:$PG_PORT}"
API="http://localhost:$API_PORT" WEB="http://localhost:$WEB_PORT"
DB="walk_alone_$API_PORT" TEMPLATE="walk_alone_template_$API_PORT"
WEB_PID="" MAIN_PID=""
if [ -z "${ALONE_CONTAINERS:-}" ]; then
  if docker image inspect python:3.12-alpine >/dev/null 2>&1; then ALONE_CONTAINERS=1; else ALONE_CONTAINERS=0; fi
fi
export ALONE_CONTAINERS
mkdir -p "$STATE"

for port in "$API_PORT" "$WEB_PORT"; do
  if curl -s -o /dev/null -m 2 "http://localhost:$port/"; then echo "port $port is in use (ALONE_API_PORT, ALONE_WEB_PORT)" >&2; exit 100; fi
done
stop() {
  if [ -n "$MAIN_PID" ]; then kill "$MAIN_PID" 2>/dev/null || true; wait "$MAIN_PID" 2>/dev/null || true; fi
  if [ -n "$WEB_PID" ]; then kill "$WEB_PID" 2>/dev/null || true; fi
  for name in "$DB" "$TEMPLATE"; do "$PY" "$ROOT/scripts/alone_db.py" drop "$PG" "$name" >/dev/null 2>&1 || true; done
  if [ -z "${ALONE_PG_URL:-}" ] && [ "${ALONE_KEEP:-0}" != 1 ]; then docker rm -f "$PG_CONTAINER" >/dev/null 2>&1 || true; fi
}
trap stop EXIT
trap 'exit 130' INT TERM HUP

pg_ready() { "$PY" -c "import psycopg,sys; psycopg.connect(sys.argv[1].replace('+psycopg','')+'/postgres', connect_timeout=3).close()" "$PG" >/dev/null 2>&1; }
if ! pg_ready; then
  [ -z "${ALONE_PG_URL:-}" ] || { echo "no Postgres at the address in ALONE_PG_URL" >&2; exit 100; }
  image="$(sed -n 's/^PG_IMAGE="\(.*\)"$/\1/p' "$ROOT/scripts/ci_local.sh")"  # the pinned image of the CI jobs
  docker rm -f "$PG_CONTAINER" >/dev/null 2>&1 || true
  docker run -d --name "$PG_CONTAINER" --tmpfs /var/lib/postgresql/data:rw,size=2g -e POSTGRES_PASSWORD=pg \
    -p "127.0.0.1:$PG_PORT:5432" "$image" -c fsync=off -c synchronous_commit=off -c full_page_writes=off >/dev/null
  for _ in $(seq 1 60); do if pg_ready; then sleep 2; if pg_ready; then break; fi; fi; sleep 1; done
  pg_ready || { echo "Postgres did not come up" >&2; exit 100; }
fi

# The schema once, from the real migrations; every phase of every module gets a copy of it.
"$PY" "$ROOT/scripts/alone_db.py" create "$PG" "$TEMPLATE"
(cd "$SVC" && PYTHONPATH="$SVC" AGORA_ENV=dev AGORA_DATABASE_URL="$PG/$TEMPLATE" "$PY" -m alembic upgrade head) >"$STATE/migrate.log" 2>&1 \
  || { tail -n 30 "$STATE/migrate.log" >&2; exit 100; }

# One production build, used again until a source file changes.
cd "$ROOT/web"
if [ "${ALONE_REBUILD:-0}" = 1 ] || [ ! -f .next/BUILD_ID ] || [ ! -f .next/alone-built-from ] || [ -n "$(find src public next.config.ts package-lock.json -newer .next/alone-built-from -type f | head -n 1)" ]; then
  echo "building the web app"
  mkdir -p .next; touch "$STATE/build-started"  # a file changed while it builds must count as newer
  NEXT_TELEMETRY_DISABLED=1 node node_modules/next/dist/bin/next build >"$STATE/build.log" 2>&1 || { tail -n 30 "$STATE/build.log" >&2; exit 100; }
  touch -r "$STATE/build-started" .next/alone-built-from
fi
NEXT_PUBLIC_API_URL="$API" NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_DEV_AUTH=1 NEXT_TELEMETRY_DISABLED=1 \
  node node_modules/next/dist/bin/next start -p "$WEB_PORT" >"$STATE/web.log" 2>&1 &
WEB_PID=$!
for _ in $(seq 1 60); do if curl -sf -o /dev/null "$WEB/signin"; then break; fi; sleep 1; done
curl -sf -o /dev/null "$WEB/signin" || { tail -n 30 "$STATE/web.log" >&2; exit 100; }

NODE_PATH="${NODE_PATH:-$(npm root -g)}" ALONE_WEB_URL="$WEB" ALONE_API_URL="$API" ALONE_API_PORT="$API_PORT" ALONE_PG_URL="$PG" \
  ALONE_STATE="$STATE" ALONE_DB="$DB" ALONE_TEMPLATE="$TEMPLATE" ALONE_PY="$PY" node "$ROOT/web/e2e/alone.live.mjs" "$@" &
MAIN_PID=$!
rc=0
wait "$MAIN_PID" || rc=$?
MAIN_PID=""
exit "$rc"
