#!/usr/bin/env bash
# Run a House Exam against a local model endpoint with egress limited to that endpoint. See README.md.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENDPOINT="" LOCK=1 DRY=0 ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --endpoint) ENDPOINT="${2:-}"; ARGS+=("$1" "$ENDPOINT"); shift 2;;
    --bundle|--model|--out|--style|--judge-model) ARGS+=("$1" "${2:-}"); shift 2;;
    --scores-only) ARGS+=("$1"); shift;;
    --no-lock-egress) LOCK=0; shift;; --dry-run) DRY=1; shift;;
    *) echo "unknown arg $1" >&2; exit 2;;
  esac
done
[[ -n "$ENDPOINT" ]] || { echo "need --bundle --endpoint --model" >&2; exit 2; }

# host and port of the endpoint; https without a port means 443, and [::1] style addresses work
read -r IP PORT FAMILY < <(python3 - "$ENDPOINT" <<'PY'
import socket, sys
from urllib.parse import urlsplit
u = urlsplit(sys.argv[1])
port = u.port or (443 if u.scheme == "https" else 80)
try:
    info = socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)[0]
except OSError:
    sys.exit("cannot find the endpoint's address")
print(info[4][0], port, "ip6" if info[0] == socket.AF_INET6 else "ip")
PY
)
[[ -n "${IP:-}" ]] || exit 2

RULES="table inet agora_exam {
  chain out { type filter hook output priority 0; policy drop;
    oif lo accept
    ct state established,related accept
    $FAMILY daddr $IP tcp dport $PORT accept
  }
}"

if [[ $DRY -eq 1 ]]; then echo "$RULES"; exit 0; fi
if [[ $LOCK -eq 1 ]]; then
  command -v nft >/dev/null || { echo "locking egress needs nftables (Linux). On another system limit it yourself and pass --no-lock-egress" >&2; exit 2; }
  trap 'nft delete table inet agora_exam 2>/dev/null || true' EXIT
  echo "$RULES" | nft -f -
fi
python3 "$HERE/exam_runner.py" ${ARGS[@]+"${ARGS[@]}"}
