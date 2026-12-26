#!/usr/bin/env bash
# Health check for Agora's small server. Exit 0 = healthy. Usage: infra/deploy/small-server/health.sh [--services] [domain]
# Also fails when the newest backup is too old and when the disk is nearly full; --services looks at the services only.
# Asks Caddy on this machine the way visitors reach it (tunnel: plain HTTP on 127.0.0.1; direct: HTTPS on 443), so a
# pass means only DNS / the tunnel stands between members and Agora. Prints status lines only, never a secret.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
services_only=0; if [ "${1:-}" = --services ]; then services_only=1; shift; fi
prefix="$(sed -n 's/^AGORA_HOST_PREFIX=//p' .env | tail -1)"
domain="${1:-$(sed -n 's/^DOMAIN=//p' .env)}"; ingress="$(sed -n 's/^AGORA_INGRESS=//p' .env)"
port="$(sed -n 's/^AGORA_TUNNEL_PORT=//p' .env)"; port="${port:-8480}"
fail=0
fetch() {  # fetch <host> <path> -> body + "\n" + status
  if [ "$ingress" = tunnel ]; then curl -s -m 15 -w '\n%{http_code}' -H "Host: $1" "http://127.0.0.1:$port$2"
  else curl -sk -m 15 -w '\n%{http_code}' --resolve "$1:443:127.0.0.1" "https://$1$2"; fi
}
check() {  # check <label> <host> <path> <expected text>
  local out code; out="$(fetch "$2" "$3")"; code="${out##*$'\n'}"
  if [ "$code" = 200 ] && grep -q -- "$4" <<<"${out%$'\n'*}"; then echo "ok    $1"; else echo "FAIL  $1 (HTTP $code)"; fail=1; fi
}
check "API"             "${prefix}api.$domain"    /healthz ok
check "sign-in service" "${prefix}id.$domain"     /realms/agora/.well-known/openid-configuration "\"issuer\":\"https://${prefix}id.$domain/realms/agora\""
check "website"         "${prefix}app.$domain"    /signin '<html'
check "chat engine"     "${prefix}chat.$domain"   /api/v1/server_settings '"result":"success"'
check "feed engine"     "${prefix}social.$domain" /health OK
code="$(fetch "${prefix}id.$domain" /admin/master/console/ | tail -1)"
if [ "$code" = 404 ]; then echo "ok    sign-in admin pages closed to visitors"; else echo "FAIL  sign-in admin pages answer $code"; fail=1; fi
"$HERE/dc" ps --format '{{.Service}} {{.State}} {{.Health}}' | awk '$2!="running" && $1!="migrate" || ($3!="" && $3!="healthy") {print "FAIL  container " $1 ": " $2 " " $3; bad=1} END {exit bad}' || fail=1
used="$(df -Pk "$HERE" 2>/dev/null | awk 'NR==2 {sub("%", "", $5); print $5}')"
if [ "${used:-0}" -ge 90 ]; then echo "FAIL  disk: $used% full"; [ "$services_only" = 1 ] || fail=1; else echo "ok    disk: ${used:-?}% full"; fi
[ "$services_only" = 1 ] || "$HERE/backup.sh" status || fail=1
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' $(docker ps -q --filter label=com.docker.compose.project=agora) 2>/dev/null | sed 's/^/mem   /'
exit $fail
