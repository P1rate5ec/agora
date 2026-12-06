#!/usr/bin/env bash
# Test server only: create test members in Keycloak (realm agora) with random passwords, written ONLY to
# /opt/agora/test-accounts.txt (mode 600, root) on the server. Idempotent (existing users keep their password).
# Members: weblive-ada, weblive-bea (used by web/e2e/*.live.mjs) and tester1..tester4 for people trying the app.
set -euo pipefail
cd "$(dirname "$0")/../.."
domain="$(sed -n 's/^DOMAIN=//p' .env)"; KC="https://id.$domain"
out=/opt/agora/test-accounts.txt; touch "$out"; chmod 600 "$out"
tok="$(curl -sf "$KC/realms/master/protocol/openid-connect/token" -d grant_type=password -d client_id=admin-cli \
  --data-urlencode "username=$(sed -n 's/^KC_ADMIN_USER=//p' .env)" \
  --data-urlencode "password=$(sed -n 's/^KC_ADMIN_PASSWORD=//p' .env)" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')"
for who in weblive-ada:Ada:Lovelace weblive-bea:Bea:Okafor tester1:Test:One tester2:Test:Two tester3:Test:Three tester4:Test:Four; do
  IFS=: read -r u first last <<<"$who"
  grep -q "^$u " "$out" && continue
  pw="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
  # The e2e signs both weblive members in with one password (AGORA_LIVE_WEB_PASSWORD).
  if [[ "$u" == weblive-* ]]; then shared="${shared:-$(awk '$1 ~ /^weblive-/ {print $2; exit}' "$out")}"; shared="${shared:-$pw}"; pw="$shared"; fi
  code="$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Authorization: Bearer $tok" -H "Content-Type: application/json" \
    "$KC/admin/realms/agora/users" --data "{\"username\":\"$u\",\"email\":\"$u@$domain\",\"emailVerified\":true,
    \"enabled\":true,\"firstName\":\"$first\",\"lastName\":\"$last\",
    \"credentials\":[{\"type\":\"password\",\"value\":\"$pw\",\"temporary\":false}]}")"
  [ "$code" = 201 ] && echo "$u $pw" >>"$out" && echo "created $u" || echo "skip $u (HTTP $code)"
done
