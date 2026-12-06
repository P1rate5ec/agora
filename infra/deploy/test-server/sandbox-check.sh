#!/usr/bin/env bash
# Test server only: prove the secure analysis sandbox end to end through the public API, and check how it is wired.
# Creates two FRESH Keycloak members (sbx-<run>-ada/-bea; random password kept only in this process), then runs
# sandbox-check.py (open a Neutral Ground, stage inputs, run a job in a sandbox container, sign, read, wipe).
# Usage (on the server): /opt/agora/infra/deploy/test-server/sandbox-check.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
dc=(sudo docker compose -f docker-compose.yml); for f in deploy/test-server/compose.*.yml; do dc+=(-f "$f"); done
fail() { echo "SANDBOX CHECK FAILED: $*"; exit 1; }

echo "== wiring"
for c in agora-api-1 agora-worker-1 agora-exec-worker-1 agora-ng-executor-1 agora-exec-docker-1; do
  m="$(sudo docker inspect --format '{{range .Mounts}}{{.Source}} {{end}}' "$c")" || fail "$c is not running"
  [[ "$m" == *docker.sock* ]] && fail "$c mounts a Docker socket"
done
echo "- no container mounts a Docker socket"
nets="$("${dc[@]}" exec -T exec-docker docker network ls --format '{{.Name}}' | sort | tr '\n' ' ')"
[ "$nets" = "host none " ] || fail "sandbox daemon has networks: $nets"
echo "- sandbox daemon has no bridge network (networks: $nets)"
[ "$(sudo docker network inspect --format '{{.Internal}}' agora_sandbox)" = true ] || fail "network sandbox is not internal"
[ "$(sudo docker network inspect --format '{{.Internal}}' agora_exec)" = true ] || fail "network exec is not internal"
echo "- networks sandbox and exec are internal (no route out)"
if "${dc[@]}" exec -T api sh -c 'python -c "import socket; socket.create_connection((\"exec-docker\", 2376), 3)"' 2>/dev/null; then
  fail "the API can reach the sandbox daemon"
fi
echo "- the API cannot reach the sandbox daemon"

echo "== live walk"
domain="$(sudo sed -n 's/^DOMAIN=//p' .env)"; KC="https://id.$domain"
run="$(date +%s | tail -c 6)"; pw="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
tok="$(curl -sf "$KC/realms/master/protocol/openid-connect/token" -d grant_type=password -d client_id=admin-cli \
  --data-urlencode "username=$(sudo sed -n 's/^KC_ADMIN_USER=//p' .env)" \
  --data-urlencode "password=$(sudo sed -n 's/^KC_ADMIN_PASSWORD=//p' .env)" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')"
for who in ada:Ada:Lovelace bea:Bea:Okafor; do
  IFS=: read -r u first last <<<"$who"
  curl -sf -o /dev/null -X POST -H "Authorization: Bearer $tok" -H "Content-Type: application/json" "$KC/admin/realms/agora/users" \
    --data "{\"username\":\"sbx-$run-$u\",\"email\":\"sbx-$run-$u@$domain\",\"emailVerified\":true,\"enabled\":true,
    \"firstName\":\"$first\",\"lastName\":\"$last\",\"credentials\":[{\"type\":\"password\",\"value\":\"$pw\",\"temporary\":false}]}"
done
CHECK_API="https://api.$domain" CHECK_KC="$KC" CHECK_APP="https://app.$domain" CHECK_PASSWORD="$pw" \
  CHECK_ADA="sbx-$run-ada" CHECK_BEA="sbx-$run-bea" python3 -I deploy/test-server/sandbox-check.py
left="$("${dc[@]}" exec -T exec-docker docker ps -aq --filter label=agora.ng.ref | wc -l)"
echo "- sandbox containers left after the run: $left"
