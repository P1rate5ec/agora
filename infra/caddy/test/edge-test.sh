#!/usr/bin/env bash
# Proof of the sign-in edge (engine-brand/edge/identity.conf.template) with the real Caddyfile, the real compose
# services and the pinned images: visitor -> Caddy (TLS) -> engine-edge nginx -> a stub in Keycloak's place.
# Its own compose project and networks, nothing published, everything removed at the end. Needs Docker, two to three minutes.
#   infra/caddy/test/edge-test.sh          (CI: scripts/ci_local.sh edge)
# EDGE_TEST_KEEP=1 leaves the containers running for a look around.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; infra="$(cd "$here/../.." && pwd)"
work="$(mktemp -d)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$infra/../scripts/lib/portable.sh"
export AGORA_EDGE_SUBNET=172.31.253.0/24 AGORA_EDGE_IP_RANGE=172.31.253.0/25 AGORA_CADDY_IP=172.31.253.200 TEST_NET4=198.51.100 TEST_ENGINE_IP=172.31.253.201
export COMPOSE_ENV_FILES="$infra/.env.example"
dc() { docker compose -p "agora-edgetest-$$" --project-directory "$infra" -f "$infra/docker-compose.yml" \
  -f "$here/edge-test.compose.yml" "$@"; }
roller="agora-edgetest-roller-$$"
cleanup() {
  docker rm -f "$roller" >/dev/null 2>&1
  [ -n "${EDGE_TEST_KEEP:-}" ] || dc --profile all down -v --remove-orphans >/dev/null 2>&1
  rm -rf "$work"
}
trap cleanup EXIT
fails=0
ok() { printf 'PASS  %s\n' "$1"; }
bad() { printf 'FAIL  %s\n      %s\n' "$1" "${2:-}"; fails=$((fails + 1)); }
is() { [ "$2" = "$3" ] && ok "$1" || bad "$1" "wanted [$3], got [$2]"; }
has() { case "$2" in *"$3"*) ok "$1" ;; *) bad "$1" "no [$3] in [${2:0:600}]" ;; esac; }
hasnt() { case "$2" in *"$3"*) bad "$1" "found [$3]" ;; *) ok "$1" ;; esac; }
between() { [ "$2" -ge "$3" ] && [ "$2" -le "$4" ] && ok "$1 ($2)" || bad "$1" "wanted $3 to $4, got $2"; }

dc config -q || exit 1
# Pulls can hit the registry's rate limit: try again before giving up.
for i in 1 2 3 4 5; do dc pull -q --policy missing caddy engine-edge keycloak visitor engine 2>/dev/null && break; sleep $((i * 10)); done
dc up -d --quiet-pull caddy engine-edge keycloak visitor engine edge6 >"$work/up.log" 2>&1 || { cat "$work/up.log"; exit 1; }

# Log retention: a second Caddy with the real Caddyfile whose midnight is a minute or two from now, an old rolled file in
# its folder and one visit. Checked at the end.
utc() { TZ=UTC0 date_at "$(($(date +%s) + $1))" +%H:%M; }  # the time of day that many seconds from now
midnight="$(utc 120)"
sed "s/roll_at 00:00/roll_at $midnight/" "$infra/caddy/Caddyfile" >"$work/Caddyfile"
mkdir "$work/logs"; echo old | gzip >"$work/logs/access-2026-01-01T00-00-00.000-time.log.gz"
docker run -d --name "$roller" --add-host app.agora.localhost:127.0.0.1 -e DOMAIN=agora.localhost -e ACME_EMAIL=ops@example.test \
  -e MINIO_MASTODON_BUCKET=feed -v "$work/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$work/logs:/data/logs" \
  "$(grep -oE 'caddy:2@sha256:[0-9a-f]{64}' "$infra/docker-compose.yml" | head -1)" >/dev/null

H=id.agora.localhost
R=/realms/agora
FORM="$R/login-actions/authenticate"; TOKEN="$R/protocol/openid-connect/token"
A="$TEST_NET4.21"; B="$TEST_NET4.22"; V="$TEST_NET4.23"; T="$TEST_NET4.24"; P="$TEST_NET4.25"; M="$TEST_NET4.26"; O="$TEST_NET4.27"
for a in $A $B $V $T $P $M $O; do dc exec -T visitor ip addr add "$a/24" dev eth0; done

# from <address> <curl arguments...>: a request by that visitor to https://id.<domain><path>
from() {
  local a="$1"; shift
  dc exec -T visitor curl -sk --max-time 20 --interface "$a" --resolve "$H:443:$TEST_NET4.200" "$@"
}
# burst <address> <count> <path> <curl arguments...>: how many passed (200) and how many were refused (429)
burst() {
  local a="$1" n="$2" path="$3"; shift 3
  from "$a" -o /dev/null -w '%{http_code}\n' "$@" "https://$H$path?n=[1-$n]" >"$work/codes"
  passed="$(grep -c '^200$' "$work/codes")"; refused="$(grep -c '^429$' "$work/codes")"
}
# denied <address> <curl arguments...>: the first refusal that address gets. A budget gives one request back every few
# seconds (every half second for tokens), so a single try right after a burst may be let through.
denied() {
  local a="$1" i out=""; shift
  for i in 1 2 3 4 5 6 7 8; do
    out="$(from "$a" -i "$@")"
    case "${out%%$'\n'*}" in *" 429"*) printf '%s' "$out"; return ;; esac
  done
  printf 'never refused: %s' "$out"
}
for _ in $(seq 1 60); do [ "$(from "$V" -o /dev/null -w '%{http_code}' "https://$H/ready")" = 200 ] && break; sleep 1; done

# The visit answers 502 (nothing runs behind it); ask again until this Caddy is up and has logged one. The log is read
# inside the container: Caddy keeps it readable by its own user only.
visited() { docker exec "$roller" grep -q '"status":502' /data/logs/access.log 2>/dev/null; }
for _ in $(seq 1 30); do
  docker exec "$roller" wget -q --no-check-certificate -O /dev/null https://app.agora.localhost/ 2>/dev/null
  visited && break
  sleep 1
done
is "the retention check's Caddy logged a visit" "$(visited && echo yes)" yes

echo "== sign-in works, and Keycloak sees the right visitor"
for step in "GET $R/protocol/openid-connect/auth?client_id=agora-web" "GET $FORM?execution=1" "POST $FORM?execution=1" \
            "POST $TOKEN" "GET $R/protocol/openid-connect/certs" "POST $R/login-actions/registration" \
            "POST $R/login-actions/reset-credentials" "POST $R/protocol/openid-connect/logout"; do
  m="${step%% *}"; p="${step#* }"; d=(); [ "$m" = POST ] && d=(--data "username=a&password=b")
  has "$m ${p%%\?*}" "$(from "$V" ${d[@]+"${d[@]}"} "https://$H$p")" \
    "$m $p for=[$V] proto=[https] host=[$H] fhost=[$H] port=[] real=[] fwd=[] prefix=[]"
done
has "forwarding headers sent by the visitor never reach Keycloak" "$(from "$V" -H "X-Forwarded-For: 203.0.113.9" \
  -H "X-Real-IP: 203.0.113.9" -H "Forwarded: for=203.0.113.9" -H "X-Forwarded-Proto: http" -H "X-Forwarded-Port: 1" \
  -H "X-Forwarded-Host: evil.example" -H "X-Forwarded-Prefix: /x" "https://$H/x")" \
  "for=[$V] proto=[https] host=[$H] fhost=[$H] port=[] real=[] fwd=[] prefix=[]"
is "the operators' pages stay closed" "$(from "$V" -o /dev/null -w '%{http_code}' "https://$H/admin/")" 404
for p in "$R/login-actions;x=1/authenticate" "/admin;x=1/" "/realms/master;x/account" "$R%2flogin-actions" "$R//x/../y"; do
  is "ambiguous path refused: $p" "$(from "$V" --path-as-is -o /dev/null -w '%{http_code}' "https://$H$p")" 400
done
is "nor does an encoded detour open them" "$(from "$V" --path-as-is -o /dev/null -w '%{http_code}' "https://$H$R/%2e%2e/master/")" 404
is "a semicolon in the query is fine" "$(from "$V" -o /dev/null -w '%{http_code}' "https://$H$R/protocol/openid-connect/auth?a=1;b=//x/../y")" 200

echo "== a password burst is refused, whatever address it claims"
burst "$A" 120 "$FORM" --data "username=a&password=b" -H "X-Forwarded-For: $B"
is "a class of 60 signs in at once, password and code" "$passed/$refused" 120/0
burst "$A" 60 "$FORM" --data "username=a&password=b" -H "X-Forwarded-For: 203.0.113.7, 203.0.113.8" -H "X-Real-IP: 203.0.113.7" -H "Forwarded: for=203.0.113.7"
between "past that the same address is refused, spoofed headers or not: only what trickles back passes" "$passed" 0 10
is "every other answer was 429" "$((passed + refused))" 60
has "another body or method does not help" "$(denied "$A" -X PUT "https://$H/anything")" " 429"
has "a GET that brings a form does not help" "$(denied "$A" -X GET --data 'username=a&password=b' "https://$H$FORM")" " 429"
is "the claimed address was not charged" "$(from "$B" -o /dev/null -w '%{http_code}' --data 'username=a' "https://$H$FORM")" 200

echo "== what the refused visitor gets"
page="$(denied "$A" -H 'Accept: text/html,application/xhtml+xml' --data x=1 "https://$H$FORM")"
has "status 429" "$page" " 429"
has "Retry-After" "$(tr 'A-Z' 'a-z' <<<"$page")" "retry-after: 60"
has "a page with Agora's name" "$page" "<title>Too many sign-in attempts | Agora</title>"
hasnt "no engine or server name" "$(tr 'A-Z' 'a-z' <<<"$page")" nginx
has "apps get JSON" "$(denied "$A" --data x=1 "https://$H$FORM")" '{"error":"temporarily_unavailable"'

echo "== theme files, keys and discovery are never limited"
for p in /resources/abc/login/agora/css/agora.css "$R/protocol/openid-connect/certs" "$R/.well-known/openid-configuration"; do
  burst "$A" 400 "$p"; is "400 x $p" "$passed/$refused" 400/0
done

echo "== other budgets"
burst "$M" 80 "$R/login-actions/reset-credentials" --data "username=a"
between "reset mail: about 60 pass" "$passed" 60 66
has "sign-up shares it" "$(denied "$M" --data x=1 "https://$H$R/login-actions/registration")" " 429"
is "signing in from there still works" "$(from "$M" -o /dev/null -w '%{http_code}' --data x=1 "https://$H$FORM")" 200
burst "$T" 200 "$TOKEN" --data "grant_type=refresh_token"
between "token renewals: about 120 pass" "$passed" 120 150
has "token refusal is OAuth-shaped JSON, browser or not" "$(denied "$T" -H 'Accept: text/html' --data x=1 "https://$H$TOKEN")" '{"error":"temporarily_unavailable"'
is "an odd spelling of the token path falls into the tighter budget" "$(burst "$O" 160 "$R/protocol/openid-connect/%74oken" --data x=1; [ "$passed" -le 135 ] && echo yes)" yes
burst "$P" 450 "$R/protocol/openid-connect/auth"
between "sign-in pages: about 300 pass" "$passed" 300 400

echo "== IPv6 counts per /64 (the edge alone, with visitor addresses as Caddy would hand them over)"
six() { local a="$1"; shift; dc exec -T engine curl -s -o /dev/null -w '%{http_code}\n' -H "X-Forwarded-For: $a" --data x=1 "$@"; }
E6="http://edge6:8083$FORM"
between "first address of the network" "$(six 2001:db8:0:1::5 "$E6?n=[1-160]" | grep -c 200)" 120 135
between "second address of the same /64: only what trickles back" "$(six 2001:db8:0:1:ffff:2:3:4 "$E6?n=[1-20]" | grep -c 200)" 0 3
between "however it is written" "$(six 2001:0DB8:0000:0001::0009 "$E6?n=[1-20]" | grep -c 200)" 0 3
is "another /64 is not" "$(six 2001:db8:0:2::5 "$E6")" 200
is "nor is an IPv4 visitor" "$(six 203.0.113.5 "$E6")" 200

echo "== the engines' token calls, and only those"
eng() { dc exec -T engine curl -sk --max-time 60 --resolve "$H:443:$AGORA_CADDY_IP" -o /dev/null -w '%{http_code}\n' "$@"; }
is "300 token calls by an engine pass" "$(eng --data x=1 "https://$H$TOKEN?n=[1-300]" | grep -c 200)" 300
between "its form posts are limited like anyone's" "$(eng --data x=1 "https://$H$FORM?n=[1-160]" | grep -c 200)" 120 135
gw() { curl -sk --noproxy '*' --max-time 60 --resolve "$H:443:$AGORA_CADDY_IP" -o /dev/null -w '%{http_code}\n' "$@"; }
if [ "$(uname -s)" = Darwin ]; then echo "SKIP  the network's gateway address (Docker on a Mac runs in a virtual machine: no route from here)"
else between "the network's gateway address is a visitor, not an engine" "$(gw --data x=1 "https://$H$TOKEN?n=[1-200]" | grep -c 200)" 120 160; fi
is "nobody but Caddy may talk to the sign-in edge" "$(dc exec -T engine curl -s -o /dev/null -w '%{http_code}' \
  -H "X-Forwarded-For: $B" http://engine-edge:8083/x)" 403

echo "== sign-in server down"
dc stop -t 1 keycloak >/dev/null 2>&1
page="$(from "$V" -i -H 'Accept: text/html' "https://$H$R/account")"
has "a page with Agora's name" "$page" "<title>Sign-in is not available right now | Agora</title>"
has "with a 5xx status" "$page" " 50"

echo "== no address in any log"
dc exec -T caddy cat /data/logs/access.log >"$work/access.log"
dc logs --no-color --no-log-prefix engine-edge edge6 >"$work/edge.log" 2>&1
dc logs --no-color --no-log-prefix caddy >"$work/caddy.log" 2>&1
is "Caddy wrote its access log" "$([ "$(grep -c '"status":429' "$work/access.log")" -gt 50 ] && echo yes)" yes
is "the edge counted its refusals" "$(grep -c '"edge":"identity","refused":"form"' "$work/edge.log" | awk '{print ($1 > 50) ? "yes" : "no"}')" yes
for f in access edge caddy; do
  hit="$(grep -nE "${TEST_NET4//./\\.}\.2[0-9]|203\.0\.113\.|2001:0?db8|evil\.example" "$work/$f.log" | head -n 2)"
  is "$f log has no visitor address" "$hit" ""
done

echo "== access log retention"
until [ "$(utc 0)" = "$midnight" ] || [ "$(utc -60)" = "$midnight" ]; do sleep 1; done
# How many rolled files, and the size of the current one. While Caddy compresses the rolled file there are two of it.
rolled() { echo "$(find "$work/logs" -name 'access-*-time.log*' ! -name '*2026-01-01*' | count_lines)/$(file_size "$work/logs/access.log")"; }
for _ in $(seq 1 20); do
  [ "$(rolled)" = 1/0 ] && [ ! -e "$work/logs/access-2026-01-01T00-00-00.000-time.log.gz" ] && break
  sleep 1
done
is "Caddy rolls at midnight without a visitor" "$(rolled)" 1/0
is "and deletes what is too old" "$(find "$work/logs" -name '*2026-01-01*' | count_lines)" 0

echo
[ "$fails" = 0 ] && echo "EDGE TEST PASSED" || { echo "EDGE TEST: $fails failed"; exit 1; }
