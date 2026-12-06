#!/usr/bin/env bash
# Test server only: money rails in TEST MODE (compose.money.yml: Bitcoin Core regtest, stripe-mock, BTCPay). Makes the
# random per-server secrets (infra/.env), points the API/worker at the rails (env/*-transitional.env), makes the fee
# wallet and the BTCPay store/key (money-bootstrap.py), takes escrow_card, escrow_chain, payments_card and
# payments_crypto off AGORA_ALLOW_FAKE_PROVIDERS and recreates api + worker. Never prints a secret. Idempotent; touches
# only money settings. Usage (from anywhere, after setup.sh and bootstrap.sh): infra/deploy/test-server/money.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
DC=("$HERE/dc")
kv_in() {  # kv_in <file> KEY=VALUE...   (set or add, as root)
  local f="$1" kv k; shift
  for kv in "$@"; do k="${kv%%=*}"
    if sudo grep -q "^$k=" "$f"; then sudo sed -i "s|^$k=.*|$kv|" "$f"; else echo "$kv" | sudo tee -a "$f" >/dev/null; fi
  done
}
env_of() { sudo sed -n "s/^$1=//p" .env; }
rnd() { openssl rand -hex "${1:-24}"; }
for k in BTC_RPC_PASSWORD BTCPAY_DB_PASSWORD BTCPAY_ADMIN_PASSWORD; do [ -n "$(env_of $k)" ] || kv_in .env "$k=$(rnd)"; done
[ -n "$(env_of MONEY_STRIPE_KEY)" ] || kv_in .env "MONEY_STRIPE_KEY=sk_test_$(rnd 12)"   # stripe-mock takes any sk_test_
[ -n "$(env_of MONEY_STRIPE_WHSEC)" ] || kv_in .env "MONEY_STRIPE_WHSEC=whsec_$(rnd 16)"
btcpw="$(env_of BTC_RPC_PASSWORD)"
if [ -z "$(env_of BTC_RPC_AUTH)" ]; then  # rpcauth keeps the node's password off its command line; quoted: literal $
  salt="$(rnd 16)"; hm="$(printf %s "$btcpw" | openssl dgst -sha256 -hmac "$salt" -r | cut -d' ' -f1)"
  echo "BTC_RPC_AUTH='agora:$salt\$$hm'" | sudo tee -a .env >/dev/null
fi
stripe="$(env_of MONEY_STRIPE_KEY)"; whsec="$(env_of MONEY_STRIPE_WHSEC)"
for f in env/api-transitional.env env/worker-transitional.env; do
  kv_in "$f" AGORA_ESCROW_CARD_PROVIDER=stripe "AGORA_ESCROW_STRIPE_SECRET_KEY=$stripe" \
    "AGORA_ESCROW_STRIPE_WEBHOOK_SECRET=$whsec" AGORA_ESCROW_STRIPE_API_BASE=http://stripe-mock:12111 \
    AGORA_ESCROW_CHAIN_PROVIDER=bitcoin_core AGORA_ESCROW_BTC_RPC_URL=http://bitcoind:18443 AGORA_ESCROW_BTC_RPC_USER=agora \
    "AGORA_ESCROW_BTC_RPC_PASSWORD=$btcpw" AGORA_ESCROW_BTC_NETWORK=regtest AGORA_ESCROW_BTC_ALLOW_REGTEST=true \
    AGORA_ESCROW_BTC_MIN_CONF=1 AGORA_ESCROW_BTC_WALLET=agora-watch AGORA_PAYMENTS_CARD_PROVIDER=stripe \
    "AGORA_PAYMENTS_STRIPE_SECRET_KEY=$stripe" "AGORA_PAYMENTS_STRIPE_WEBHOOK_SECRET=$whsec" \
    AGORA_PAYMENTS_STRIPE_API_BASE=http://stripe-mock:12111
done
"${DC[@]}" --profile money up -d bitcoind stripe-mock btcpay-db nbxplorer btcpay
"${DC[@]}" --profile all build api worker
out="$(sudo mktemp)"; trap 'sudo rm -f "$out"' EXIT
"${DC[@]}" --profile all run --rm --no-deps -T -v "$HERE/money-bootstrap.py:/money-bootstrap.py:ro" \
  -e BTCPAY_ADMIN_PASSWORD="$(env_of BTCPAY_ADMIN_PASSWORD)" api python /money-bootstrap.py | sudo tee "$out" >/dev/null
while IFS='=' read -r k v; do
  [[ "$k" =~ ^AGORA_[A-Z_]+$ ]] && for f in env/api-transitional.env env/worker-transitional.env; do kv_in "$f" "$k=$v"; done
done < <(sudo cat "$out")
fakes=",$(env_of AGORA_ALLOW_FAKE_PROVIDERS),"
for k in escrow_card escrow_chain payments_card payments_crypto; do fakes="${fakes//,$k,/,}"; done
fakes="${fakes#,}"; kv_in .env "AGORA_ALLOW_FAKE_PROVIDERS=${fakes%,}"
"${DC[@]}" --profile all up -d --force-recreate api worker
echo "money rails ready in test mode (settings written to env files, never printed)"
