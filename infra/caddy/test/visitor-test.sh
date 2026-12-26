#!/usr/bin/env bash
# Whose address the services see on the small server, in both ingress modes, with the real compose files, the real
# generated Caddyfile and the pinned images: visitor -> (tunnel) -> Caddy -> engine-edge -> a stub for each backend.
# Its own compose project and networks; publishes one loopback port in tunnel mode; removes everything at the end.
#   infra/caddy/test/visitor-test.sh          (CI: scripts/ci_local.sh edge). Needs Docker, about a minute.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; infra="$(cd "$here/../.." && pwd)"
small="$infra/deploy/small-server"
work="$(mktemp -d)"; chmod 755 "$work"
export AGORA_EDGE_SUBNET=172.31.252.0/24 AGORA_EDGE_IP_RANGE=172.31.252.0/25 AGORA_CADDY_IP=172.31.252.200
export TEST_NET4=198.51.100 TEST_INSIDE_IP=172.31.252.201 TEST_CADDYFILE="$work/Caddyfile" COMPOSE_ENV_FILES="$infra/.env.example"
export AGORA_TUNNEL_PORT="${TEST_PORT:-18480}"
export -n AGORA_TUNNEL_PEER 2>/dev/null; unset AGORA_TUNNEL_PEER
D=agora.localhost
mode=tunnel
dc() {
  local extra=(-f "$small/compose.tunnel.yml"); [ "$mode" = direct ] && extra=(-f "$here/visitor-test.direct.yml")
  docker compose -p "agora-visitortest-$$" --project-directory "$infra" -f "$infra/docker-compose.yml" \
    -f "$small/compose.small.yml" "${extra[@]}" -f "$here/visitor-test.compose.yml" "$@"
}
cleanup() { dc --profile all down -v --remove-orphans >/dev/null 2>&1; rm -rf "$work"; }
trap cleanup EXIT
fails=0
ok() { printf 'PASS  %s\n' "$1"; }
bad() { printf 'FAIL  %s\n      %s\n' "$1" "${2:-}"; fails=$((fails + 1)); }
is() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "wanted [$3], got [$2]"; fi; }
has() { case "$2" in *"$3"*) ok "$1" ;; *) bad "$1" "no [$3] in [${2:0:400}]" ;; esac; }
SPOOF=(-H "X-Forwarded-For: 203.0.113.66" -H "X-Real-IP: 203.0.113.66" -H "Forwarded: for=203.0.113.66"
       -H "X-Forwarded-Host: evil.example" -H "X-Forwarded-Proto: http")
FORM=/realms/agora/login-actions/authenticate

# everywhere <description> <address expected> <how to ask, a function taking host, path and curl arguments>
everywhere() {
  local d="$1" want="$2" ask="$3" x name path; shift 3
  for x in api:/healthz app:/ id:/realms/agora/account media:/feed/a/b; do
    name="${x%%:*}"; path="${x#*:}"
    has "$d: $name" "$("$ask" "$name.$D" "$path" "$@")" "for=[$want] proto=[https] fhost=[$name.$D]"
  done
  has "$d: feed, live updates" "$("$ask" "social.$D" /api/v1/streaming/x "$@")" "for=[$want] proto=[https]"
  # The chat and feed engines read the list from the right and skip Agora's own proxies (LOADBALANCER_IPS,
  # TRUSTED_PROXY_IP), so what counts is the entry just before Caddy's.
  for x in chat social; do
    has "$d: $x" "$("$ask" "$x.$D" /x "$@")" "for=[$want, $AGORA_CADDY_IP] proto=[https]"
  done
  has "$d: feed, who runs this server" "$("$ask" "social.$D" /api/v1/instance "$@")" "for=[$want, $AGORA_CADDY_IP] proto=[https]"
}
ready() {  # ready <function that asks>
  local i; for i in $(seq 60); do case "$("$1" "id.$D" /x) $("$1" "chat.$D" /x)" in *"for=["*"for=["*) return 0 ;; esac; sleep 1; done
  echo "did not start"; dc logs --tail 20; exit 1
}
refused() { grep -c '^429$'; }

if [ "$(uname -s)" = Darwin ]; then echo "SKIP  tunnel mode (Docker on a Mac hands loopback connections over differently; the server is Linux)"
else
  echo "== tunnel mode"
  python3 "$small/make-caddyfile.py" "$infra/caddy/Caddyfile" "$work/Caddyfile" --tunnel >/dev/null || exit 1
  # The same steps as install.sh: make the network, look up where the tunnel's connections come from, start.
  dc --profile proxy create caddy >"$work/up.log" 2>&1 || { cat "$work/up.log"; exit 1; }
  AGORA_TUNNEL_PEER="$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' "agora-visitortest-$$_edge")"; export AGORA_TUNNEL_PEER
  dc up -d --no-deps caddy engine-edge stub inside >"$work/up.log" 2>&1 || { cat "$work/up.log"; exit 1; }
  # What cloudflared on this host does: plain HTTP to the loopback port, the visitor's address in CF-Connecting-IP
  # (Cloudflare writes that header itself and replaces a visitor's copy), the visitor's own headers passed along.
  tun() { local h="$1" p="$2"; shift 2; curl -s --noproxy '*' --max-time 20 -H "Host: $h" "$@" "http://127.0.0.1:$AGORA_TUNNEL_PORT$p"; }
  as() { local v="$1"; shift; tun "$@" -H "CF-Connecting-IP: $v"; }
  a4() { as 198.51.100.7 "$@"; }; a6() { as 2001:db8:5::7 "$@"; }
  ready tun
  everywhere "IPv4 visitor" 198.51.100.7 a4
  everywhere "IPv4 visitor who sends forwarding headers" 198.51.100.7 a4 "${SPOOF[@]}"
  everywhere "IPv6 visitor" 2001:db8:5::7 a6
  has "a health check on this machine counts as the tunnel's end" "$(tun "api.$D" /healthz)" "for=[$AGORA_TUNNEL_PEER]"
  is "one visitor uses up a sign-in budget" "$(a4 "id.$D" "$FORM?n=[1-160]" -o /dev/null -w '%{http_code}\n' --data x=1 | refused | awk '{print ($1 > 20) ? "yes" : "no"}')" yes
  is "another visitor still signs in" "$(as 198.51.100.8 "id.$D" "$FORM" -o /dev/null -w '%{http_code}' --data x=1)" 200
  ins() { local h="$1" p="$2"; shift 2; dc exec -T inside curl -s --max-time 20 -H "Host: $h" "$@" "http://$AGORA_CADDY_IP$p"; }
  everywhere "another container claiming to be the tunnel" "$TEST_INSIDE_IP" ins -H "CF-Connecting-IP: 198.51.100.9" "${SPOOF[@]}"
  is "the operators' pages stay closed" "$(a4 "id.$D" /admin/ -o /dev/null -w '%{http_code}')" 404
  is "also to a visitor claiming to be this machine" "$(as 127.0.0.1 "id.$D" /admin/ -o /dev/null -w '%{http_code}')" 404
  dc --profile all down -v --remove-orphans >/dev/null 2>&1
fi

echo "== direct mode"
mode=direct
python3 "$small/make-caddyfile.py" "$infra/caddy/Caddyfile" "$work/Caddyfile" >/dev/null || exit 1
dc up -d --no-deps caddy engine-edge stub inside visitor >"$work/up.log" 2>&1 || { cat "$work/up.log"; exit 1; }
for a in 21 22; do dc exec -T visitor ip addr add "$TEST_NET4.$a/24" dev eth0; done
from() { local a="$1" h="$2" p="$3"; shift 3
  dc exec -T visitor curl -sk --max-time 20 --interface "$a" --resolve "$h:443:$TEST_NET4.200" "$@" "https://$h$p"; }
v1() { from "$TEST_NET4.21" "$@"; }; v2() { from "$TEST_NET4.22" "$@"; }
ready v2
everywhere "visitor" "$TEST_NET4.21" v1
everywhere "visitor who sends forwarding and tunnel headers" "$TEST_NET4.21" v1 -H "CF-Connecting-IP: 203.0.113.66" "${SPOOF[@]}"
is "one visitor uses up a sign-in budget, whatever address it claims" "$(v1 "id.$D" "$FORM?n=[1-160]" -o /dev/null -w '%{http_code}\n' \
  -H "CF-Connecting-IP: 203.0.113.1" --data x=1 | refused | awk '{print ($1 > 20) ? "yes" : "no"}')" yes
is "another visitor still signs in" "$(v2 "id.$D" "$FORM" -o /dev/null -w '%{http_code}' --data x=1)" 200

echo
if [ "$fails" = 0 ]; then echo "VISITOR TEST PASSED"; else echo "VISITOR TEST: $fails failed"; exit 1; fi
