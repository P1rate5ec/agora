#!/usr/bin/env bash
# Walks the switched-off AI features (My AI, drafts, pre-screen, study rooms, group assistant, bots, "connect your AI"
# over MCP, signed skills) in Chromium against the real API on a throwaway SQLite database. Nothing leaves this machine.
#   scripts/hidden_ai.sh              start API + web, run web/e2e/hidden-ai.local.mjs, stop both
# Needs: the services venv, `npm ci` in web/, Playwright with Chromium (PLAYWRIGHT_MODULE=<node_modules/playwright> if it
# is not in web/), and for the MCP steps a Python with the official SDK: python3 -m venv /tmp/mcpv && /tmp/mcpv/bin/pip
# install mcp (MCP_PY=/tmp/mcpv/bin/python). Settings: WALK_API_PORT, WALK_WEB_PORT, WALK_STATE, WALK_SHOTS, PY.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=lib/portable.sh
. "$ROOT/scripts/lib/portable.sh"
PY="${PY:-$ROOT/services/.venv/bin/python}"
API_PORT="${WALK_API_PORT:-58931}"
WEB_PORT="${WALK_WEB_PORT:-58932}"
RECV_PORT="${WALK_RECEIVER_PORT:-58933}"
STATE="${WALK_STATE:-/tmp/agora-hidden-ai}"
SHOTS="${WALK_SHOTS:-$STATE/shots}"
mkdir -p "$STATE" "$SHOTS"
rm -f "$STATE/walk.db"
API="http://localhost:$API_PORT"
WEB="http://localhost:$WEB_PORT"
API_PID=""
WEB_PID=""

# Each server gets its own process group, so stopping it also stops the children npx leaves behind.
set -m
stop() {
  [ -n "$WEB_PID" ] && kill -- "-$WEB_PID" 2>/dev/null || true
  [ -n "$API_PID" ] && kill -- "-$API_PID" 2>/dev/null || true
  kill_port "$WEB_PORT"
}
trap stop EXIT
trap 'exit 130' INT TERM HUP
for port in "$API_PORT" "$WEB_PORT" "$RECV_PORT"; do
  if curl -s -o /dev/null "http://localhost:$port"; then echo "port $port is in use (WALK_API_PORT, WALK_WEB_PORT, WALK_RECEIVER_PORT)" >&2; exit 2; fi
done

(cd "$STATE" && PYTHONPATH="$ROOT/services" AGORA_ENV=dev AGORA_DEV_AUTH=true AGORA_FEATURES_ENABLED=all \
  AGORA_DB_CREATE_ALL=1 AGORA_DATABASE_URL="sqlite+pysqlite:///$STATE/walk.db" AGORA_PUBLIC_BASE_URL="$API" \
  AGORA_WEB_URL="$WEB" AGORA_CORS_ORIGINS="$WEB" AGORA_WALK_API_PORT="$API_PORT" \
  AGORA_RATE_CLASS_AI_PER_MINUTE=600 AGORA_USER_RATE_LIMIT_PER_MINUTE=3000 AGORA_IP_RATE_LIMIT_PER_MINUTE=6000 \
  AGORA_WALK_RECEIVER="http://127.0.0.1:$RECV_PORT" exec "$PY" "$ROOT/scripts/hidden_ai_server.py") >"$STATE/api.log" 2>&1 &
API_PID=$!
(cd "$ROOT/web" && NEXT_PUBLIC_API_URL="$API" NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_DEV_AUTH=1 NEXT_TELEMETRY_DISABLED=1 \
  exec npx next dev --webpack -p "$WEB_PORT") >"$STATE/web.log" 2>&1 &
WEB_PID=$!
for _ in $(seq 1 90); do curl -sf "$API/healthz" >/dev/null 2>&1 && break; sleep 1; done
curl -sf "$API/healthz" >/dev/null || { tail -30 "$STATE/api.log"; exit 1; }
for _ in $(seq 1 90); do curl -sf -o /dev/null "$WEB/signin" && break; sleep 2; done
curl -sf -o /dev/null "$WEB/signin" || { tail -30 "$STATE/web.log"; exit 1; }

AGORA_WALK_WEB="$WEB" AGORA_WALK_API="$API" AGORA_WALK_RECEIVER_PORT="$RECV_PORT" AGORA_WALK_SHOTS="$SHOTS" \
  MCP_PY="${MCP_PY:-/tmp/mcpv/bin/python}" node "$ROOT/web/e2e/hidden-ai.local.mjs"
