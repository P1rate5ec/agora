#!/usr/bin/env bash
# Health check for Agora's small server. Exit 0 = healthy. Usage: infra/deploy/small-server/health.sh [--services] [domain]
# Also fails when the newest backup is too old, the disk is nearly full, the tunnel does not deliver, a certificate is about
# to run out or an update stopped half way; --services looks at the services only (what update.sh judges a version by).
# It only prints. Being told is the watchdog's work (watchdog.py), which looks at the same things every 2 minutes.
# Asks Caddy on this machine the way visitors reach it (tunnel: plain HTTP on 127.0.0.1; direct: HTTPS on 443).
# Prints status lines only, never a secret.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
services_only=0
if [ "${1:-}" = --services ]; then services_only=1; shift; fi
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
# The worker answers no requests, so ask the database whether its periodic jobs get done (the shortest run every few minutes).
idle="$("$HERE/dc" exec -T agora-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atqc "select coalesce(extract(epoch from now() - max(last_finished_at))::int / 60, -1) from core_job_runs"' 2>/dev/null | tr -d '\r')"
if [[ "$idle" =~ ^[0-9]+$ ]] && [ "$idle" -le 30 ]; then echo "ok    background jobs"
elif [ "$idle" = -1 ]; then echo "FAIL  background jobs: none has run yet"; fail=1
else echo "FAIL  background jobs: ${idle:-?} minutes since the last one ended ($HERE/dc logs --tail 50 worker)"; fail=1; fi
if [ "$services_only" = 0 ]; then
  if [ "$ingress" = tunnel ]; then
    # The way members come: public DNS, Cloudflare, cloudflared on this server. Agora's own parts use it too.
    code="$(curl -s -m 20 -o /dev/null -w '%{http_code}' "https://${prefix}api.$domain/healthz")"
    if [ "$code" = 200 ]; then echo "ok    tunnel"
    else echo "FAIL  tunnel: https://${prefix}api.$domain does not answer from outside (HTTP $code). Members cannot reach Agora. Look at"
      echo "      cloudflared here (systemctl status cloudflared) and at the tunnel in the Cloudflare dashboard (README.md, If something breaks)"; fail=1; fi
  else
    for h in app api id chat social media; do
      end="$(openssl s_client -connect 127.0.0.1:443 -servername "$prefix$h.$domain" </dev/null 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null)"
      # Caddy renews 30 days before the end; less than 10 left means that has been failing for weeks.
      if [ -z "$end" ]; then echo "FAIL  certificate of $prefix$h.$domain: none"; fail=1
      elif [ $(($(date -d "${end#*=}" +%s) - $(date +%s))) -lt 864000 ]; then echo "FAIL  certificate of $prefix$h.$domain ends ${end#*=} ($HERE/dc logs --tail 50 caddy)"; fail=1
      else certs=$((${certs:-0} + 1)); fi
    done
    [ "${certs:-0}" -lt 6 ] || echo "ok    certificates"
  fi
  roll="${AGORA_ROLLBACK_DIR:-/var/lib/agora-rollback}"   # readable by root only
  case "$(cat "$roll/last/step" 2>/dev/null)" in ""|done|went-back|prepared) ;;
    *) if flock -n "$roll/lock" true 2>/dev/null; then echo "FAIL  an update stopped half way: sudo $HERE/update.sh --rollback"; fail=1; fi ;; esac
fi
# The fullest of the disks that matter: Docker's data and this folder can be on two.
used="$(df -Pk "$HERE" /var/lib/docker 2>/dev/null | awk 'NR>1 {sub("%", "", $5); if ($5 + 0 > m) m = $5 + 0} END {print m}')"
if [ "${used:-0}" -ge 90 ]; then echo "FAIL  disk: $used% full (README.md, If something breaks)"; [ "$services_only" = 1 ] || fail=1; else echo "ok    disk: ${used:-?}% full"; fi
[ "$services_only" = 1 ] || "$HERE/backup.sh" status || fail=1
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' $(docker ps -q --filter label=com.docker.compose.project=agora) 2>/dev/null | sed 's/^/mem   /'
exit $fail
