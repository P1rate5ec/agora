#!/usr/bin/env bash
# Live proof of chats inside Agora (AGORA_CHAT_EMBED=1): the real chat engine and sign-in server behind the PRODUCTION
# edge files (infra/caddy/Caddyfile, infra/engine-brand/edge/), the real API and a production build of the web app, on
# https://{app,api,chat,id}.agora.test (names only the test browser knows). Throwaway data, fixed test passwords, nothing public.
#   scripts/live_embed.sh          up, headers, e2e, down (down runs even if something fails)
#   scripts/live_embed.sh up       stack + API + web, left running
#   scripts/live_embed.sh web      only (re)build and restart the web app
#   scripts/live_embed.sh headers  frame headers with the switch off (0) and on (1)
#   scripts/live_embed.sh e2e      web/e2e/chat-embed.live.mjs (screenshots in LIVE_EMBED_SHOTS)
#   scripts/live_embed.sh down     stop and delete everything
# A stack of its own (project LIVE_EMBED_PROJECT). Needs the API image (LIVE_WEB_API_IMAGE, default agora-api:dev) and Node.
# After an engine upgrade this is the check of the page parts listed in infra/engine-brand/README.md "Chats inside Agora".
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=lib/portable.sh
. "$ROOT/scripts/lib/portable.sh"
export COMPOSE_PROJECT_NAME="${LIVE_EMBED_PROJECT:-agora-live-embed}"
export LIVE_LOCAL_KC_PORT="${LIVE_LOCAL_KC_PORT:-58480}" LIVE_LOCAL_ZULIP_PORT="${LIVE_LOCAL_ZULIP_PORT:-58481}"
export LIVE_LOCAL_PG_PORT="${LIVE_LOCAL_PG_PORT:-58482}" LIVE_LOCAL_REDIS_PORT="${LIVE_LOCAL_REDIS_PORT:-58483}"
export LIVE_LOCAL_MAILPIT_PORT="${LIVE_LOCAL_MAILPIT_PORT:-58484}"
export LIVE_EMBED_HTTPS_PORT="${LIVE_EMBED_HTTPS_PORT:-58443}" LIVE_EMBED_STATE="${LIVE_EMBED_STATE:-/tmp/agora-embed}"
export LIVE_LOCAL_CHAT_EMBED="${LIVE_LOCAL_CHAT_EMBED:-1}" LIVE_LOCAL_APP_ORIGIN=https://app.agora.test
export LIVE_LOCAL_CHAT_HOST=chat.agora.test LIVE_LOCAL_CHAT_PROTO=https
WEB_PORT="${LIVE_EMBED_WEB_PORT:-58485}"
COMPOSE=(docker compose -f "$ROOT/infra/live-local/compose.yml" -f "$ROOT/infra/live-local/embed.yml")
KC="http://localhost:$LIVE_LOCAL_KC_PORT"
API_NAME="$COMPOSE_PROJECT_NAME-api"
PASSWORD=embed-test-only-1
DB_URL="agora:agora-test-only@db:5432/agora"
mkdir -p "$LIVE_EMBED_STATE"

caddyfile() {  # the production file, with Caddy's own certificates and this run's web port
  sed -e 's/^\([[:space:]]*\)email {\$ACME_EMAIL}/\1local_certs/' -e "s/reverse_proxy web:3000/reverse_proxy web:$WEB_PORT/" \
    "$ROOT/infra/caddy/Caddyfile" >"$LIVE_EMBED_STATE/Caddyfile"
  grep -q local_certs "$LIVE_EMBED_STATE/Caddyfile" && grep -q "web:$WEB_PORT" "$LIVE_EMBED_STATE/Caddyfile"
}

people() {  # three members who may use the chat engine, no second step; prints "ada=<id> bea=<id> lin=<id>"
  local tok role id u first last who
  tok="$(curl -sf "$KC/realms/master/protocol/openid-connect/token" -d grant_type=password -d client_id=admin-cli \
    -d username=admin -d password=admin-test-only | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')"
  kc() { curl -sf -H "Authorization: Bearer $tok" -H "Content-Type: application/json" "$@"; }
  role="$(kc "$KC/admin/realms/agora/roles/agora-member")"
  for who in ada:Ada:Lovelace bea:Bea:Okafor lin:Lin:Haoran; do
    IFS=: read -r u first last <<<"$who"
    kc -o /dev/null -X POST "$KC/admin/realms/agora/users" --data "{\"username\":\"embed-$u\",
      \"email\":\"embed-$u@agora-test.example\",\"emailVerified\":true,\"enabled\":true,\"firstName\":\"$first\",
      \"lastName\":\"$last\",\"credentials\":[{\"type\":\"password\",\"value\":\"$PASSWORD\",\"temporary\":false}]}"
    id="$(kc "$KC/admin/realms/agora/users?username=embed-$u&exact=true" | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["id"])')"
    kc -o /dev/null -X PUT "$KC/admin/realms/agora/users/$id" --data '{"requiredActions":[]}'
    kc -o /dev/null -X POST "$KC/admin/realms/agora/users/$id/role-mappings/realm" --data "[$role]"
    printf '%s=%s ' "$u" "$id"
  done
}

api() {
  local boot
  boot="$("$ROOT/infra/live-local/zulip/bootstrap.sh" "$COMPOSE_PROJECT_NAME-zulip-1" 2>/dev/null)"
  value() { sed -n "s/^$1=//p" <<<"$boot"; }
  docker rm -f "$API_NAME" >/dev/null 2>&1 || true
  docker run -d --name "$API_NAME" --network "${COMPOSE_PROJECT_NAME}_default" --network-alias api \
    -v "$ROOT/services:/src:ro" -e PYTHONPATH=/src -w /src \
    -e AGORA_DATABASE_URL="postgresql+psycopg://$DB_URL" -e AGORA_REDIS_URL=redis://redis:6379/5 \
    -e AGORA_PUBLIC_BASE_URL=https://api.agora.test -e AGORA_CORS_ORIGINS=https://app.agora.test \
    -e AGORA_OIDC_ISSUER=https://id.agora.test/realms/agora \
    -e AGORA_OIDC_JWKS_URL=http://keycloak:8080/realms/agora/protocol/openid-connect/certs \
    -e AGORA_ZULIP_URL=http://zulip-edge -e AGORA_CHAT_PUBLIC_URL=https://chat.agora.test \
    -e AGORA_ZULIP_BOT_EMAIL="$(value BOT_EMAIL)" -e AGORA_ZULIP_BOT_API_KEY="$(value BOT_KEY)" \
    -e AGORA_ZULIP_ADMIN_EMAIL="$(value ADMIN_EMAIL)" -e AGORA_ZULIP_ADMIN_API_KEY="$(value ADMIN_KEY)" \
    --entrypoint sh "${LIVE_WEB_API_IMAGE:-agora-api:dev}" \
    -c "python -m alembic upgrade head && exec python -m uvicorn agora.main:app --host 0.0.0.0 --port 8000" >/dev/null
  for _ in $(seq 1 90); do
    docker exec "$API_NAME" python -c 'import urllib.request as u; u.urlopen("http://127.0.0.1:8000/healthz")' >/dev/null 2>&1 && return 0
    sleep 1
  done
  docker logs "$API_NAME" 2>&1 | tail -30; return 1
}

web() {
  web_down
  cd "$ROOT/web"
  [ -d node_modules ] || npm ci >/dev/null
  # Built like the web image: no NEXT_PUBLIC_* value at build time (one that is there gets fixed into the pages), all of
  # them when the server starts. LIVE_EMBED_REUSE_BUILD=1 keeps the build of an earlier run of this script.
  if [ "${LIVE_EMBED_REUSE_BUILD:-0}" != 1 ] || [ ! -f .next/BUILD_ID ]; then
    env -u NEXT_PUBLIC_API_URL -u NEXT_PUBLIC_API_MOCK -u NEXT_PUBLIC_DEV_AUTH -u NEXT_PUBLIC_OIDC_ISSUER \
      -u NEXT_PUBLIC_OIDC_CLIENT_ID -u NEXT_PUBLIC_CHAT_URL -u NEXT_PUBLIC_SOCIAL_URL -u NEXT_PUBLIC_CHAT_EMBED npm run build >"$LIVE_EMBED_STATE/build.log" 2>&1 || { tail -30 "$LIVE_EMBED_STATE/build.log"; return 1; }
  fi
  NEXT_PUBLIC_API_URL=https://api.agora.test NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_DEV_AUTH=0 \
    NEXT_PUBLIC_OIDC_ISSUER=https://id.agora.test/realms/agora NEXT_PUBLIC_OIDC_CLIENT_ID=agora-web \
    NEXT_PUBLIC_CHAT_URL=https://chat.agora.test NEXT_PUBLIC_SOCIAL_URL=https://social.agora.test NEXT_PUBLIC_CHAT_EMBED=1 \
    nohup npx next start -H 0.0.0.0 -p "$WEB_PORT" >"$LIVE_EMBED_STATE/web.log" 2>&1 &
  for _ in $(seq 1 60); do curl -sf "http://localhost:$WEB_PORT/signin" >/dev/null 2>&1 && return 0; sleep 1; done
  tail -30 "$LIVE_EMBED_STATE/web.log"; return 1
}

up() {
  "$ROOT/infra/branding/scripts/build-edge.sh" >/dev/null
  caddyfile
  "${COMPOSE[@]}" up -d --wait db redis keycloak mailpit zulip zulip-edge engine-edge caddy
  "$ROOT/scripts/live_local.sh" wait-zulip
  api
  # shellcheck disable=SC2046
  docker exec -i "$API_NAME" python - $(people) <"$ROOT/infra/live-local/embed_seed.py" | tail -1 >"$LIVE_EMBED_STATE/ids.json"
  ZULIP_URL="http://localhost:$LIVE_LOCAL_ZULIP_PORT" ZULIP_HOST=chat.agora.test \
    "$ROOT/infra/engine-brand/apply.sh" >"$LIVE_EMBED_STATE/apply.log" 2>&1 || true  # the feed engine is not in this stack
  web
  echo "ready: $(cat "$LIVE_EMBED_STATE/ids.json")"
}

frame_headers() {  # what the production edge answers for the chat's first page
  "${COMPOSE[@]}" exec -T engine-edge wget -S -O /dev/null --header 'Host: chat.agora.test' --header 'X-Forwarded-Proto: https' \
    http://127.0.0.1:8081/login/ 2>&1 | tr -d '\r' | grep -iE 'x-frame-options|content-security-policy' | sed 's/^ *//' | sort
}

headers() {
  local got rc=0 want
  for flag in 0 1; do
    LIVE_LOCAL_CHAT_EMBED=$flag "${COMPOSE[@]}" up -d --no-deps engine-edge >/dev/null 2>&1; sleep 3
    got="$(frame_headers)"
    if [ $flag = 0 ]; then want="$(printf "Content-Security-Policy: frame-ancestors 'none'\nX-Frame-Options: DENY")"
    else want="Content-Security-Policy: frame-ancestors https://app.agora.test"; fi
    if [ "$got" = "$want" ]; then echo "PASS embed=$flag: $(tr '\n' ' ' <<<"$got")"
    else echo "FAIL embed=$flag: got: $got"; rc=1; fi
  done
  return $rc
}

e2e() {
  EMBED_HTTPS_PORT="$LIVE_EMBED_HTTPS_PORT" EMBED_PASSWORD="$PASSWORD" EMBED_IDS="$LIVE_EMBED_STATE/ids.json" \
    EMBED_SHOTS="${LIVE_EMBED_SHOTS:-$LIVE_EMBED_STATE/shots}" node "$ROOT/web/e2e/chat-embed.live.mjs"
}

web_down() { kill_port "$WEB_PORT"; }
down() { web_down; docker rm -f "$API_NAME" >/dev/null 2>&1 || true; "${COMPOSE[@]}" down -v --remove-orphans; }

case "${1:-all}" in
  up) up ;;
  headers) headers ;;
  e2e) e2e ;;
  web) web ;;
  down) down ;;
  all) trap down EXIT; up; headers; e2e ;;
  *) echo "usage: $0 [all|up|web|headers|e2e|down]" >&2; exit 2 ;;
esac
