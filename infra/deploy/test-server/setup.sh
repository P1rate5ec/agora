#!/usr/bin/env bash
# Prepare infra/.env for the private test server. Usage (on the server, from infra/): deploy/test-server/setup.sh <domain>
set -euo pipefail
cd "$(dirname "$0")/../.."
domain="${1:?domain, e.g. agora.example.com}"
[[ -f .env ]] || ./scripts/gen-secrets.sh
set_kv() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >>.env; fi; }
set_kv DOMAIN "$domain"
set_kv PUBLIC_SCHEME https
set_kv ACME_EMAIL ""
set_kv SMTP_HOST mailpit
set_kv SMTP_PORT 1025
set_kv SMTP_USER ""
set_kv SMTP_PASSWORD ""
set_kv SMTP_AUTH false  # the mail catcher takes no login
set_kv SMTP_FROM "no-reply@$domain"
set_kv ZULIP_ADMIN_EMAIL "admin@$domain"
ip="$(curl -fsS -H 'Metadata-Flavor: Google' http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip || true)"
[[ -n "$ip" ]] && set_kv JITSI_JVB_ADVERTISE_IP "$ip"
# Self-hosted embedding model (downloaded once on the server; no text leaves it) and the fakes accepted on purpose
# for this private test: no AI key yet, no real money, no Docker sandbox, no publishing/ORCID accounts.
set_kv AGORA_EMBEDDING_MODEL nomic-ai/nomic-embed-text-v1.5
fakes="llm,escrow_card,escrow_chain,payments_card,payments_crypto,neutralground,travelinganalysis,score,referee,publishing_zenodo,publishing_doi,publishing_orcid,ftlabs,lookthenpay,escrow_stablecoin,labrefs_orcid,coopmodel,outsidetesters"
# A real AI key (copied in from Secret Manager, never printed) means the model is real: drop "llm" from the list.
[ -n "$(sed -n 's/^ANTHROPIC_API_KEY=//p' .env)" ] && fakes="${fakes/llm,/}"
# Money rails in TEST MODE (money.sh: regtest Bitcoin Core, stripe-mock, BTCPay) take their keys off the list once
# they are configured in the API's env file.
cfg() { sed -n "s/^$1=//p" env/api-transitional.env 2>/dev/null; }
[ "$(cfg AGORA_ESCROW_CARD_PROVIDER)" = stripe ] && fakes="${fakes/escrow_card,/}"
[ "$(cfg AGORA_ESCROW_CHAIN_PROVIDER)" = bitcoin_core ] && fakes="${fakes/escrow_chain,/}"
[ "$(cfg AGORA_PAYMENTS_CARD_PROVIDER)" = stripe ] && fakes="${fakes/payments_card,/}"
[ "$(cfg AGORA_PAYMENTS_CRYPTO_PROVIDER)" = btcpay ] && fakes="${fakes/payments_crypto,/}"
set_kv AGORA_ALLOW_FAKE_PROVIDERS "$fakes"
# The scripted walks sign up fresh accounts that nobody invites, so admission is open on this server. To try the invite
# flow here: TEST_ADMISSION_MODE=invite deploy/test-server/setup.sh <domain>, then restart api and worker.
set_kv AGORA_ADMISSION_MODE "${TEST_ADMISSION_MODE:-open}"
# Every feature on for the private test (the founder, 2026-12-06), including the ones still behind flags. Workspace file
# storage uses this server's MinIO.
flags="BLINDVALIDATION CLEANTITLE COOPMODEL ESCROW_STABLECOIN FOLKLORE GRANTSHELF HUMANHAND IDEAMARKET IFWEVANISH IP_TITLES
  JOURNALS LABREFS LOOKTHENPAY OUTSIDE_TESTERS OWN_SERVER OWN_SERVER_FEE RULEBOOKS SECONDOPINION_PAID SETTLEIT_PUBLISH
  WORKSPACE_SPONSORS WORKSPACE_STORAGE"
mkey="$(sed -n 's/^MINIO_APP_ACCESS_KEY=//p' .env)"; msec="$(sed -n 's/^MINIO_APP_SECRET_KEY=//p' .env)"
for f in env/api-transitional.env env/worker-transitional.env; do
  for fl in $flags; do kv="AGORA_FLAG_$fl=1"; k="${kv%%=*}"
    if grep -q "^$k=" "$f"; then sed -i "s|^$k=.*|$kv|" "$f"; else echo "$kv" >>"$f"; fi; done
  for kv in AGORA_WORKSPACE_S3_ENDPOINT=http://minio:9000 "AGORA_WORKSPACE_S3_PUBLIC_ENDPOINT=https://media.$domain" \
            "AGORA_WORKSPACE_S3_ACCESS_KEY=$mkey" "AGORA_WORKSPACE_S3_SECRET_KEY=$msec"; do
    k="${kv%%=*}"; if grep -q "^$k=" "$f"; then sed -i "s|^$k=.*|$kv|" "$f"; else echo "$kv" >>"$f"; fi; done
  # AGORA_MATCHING_RANKER=network: the co-author network ranker, on for this private test server only (reversible
  # default approved by the project coordinator, 2026-12-12; production and infra/env examples stay classic). It
  # fails safe per viewer (matching README, audit P2-4). Turn off: set it to classic in both files, restart api + worker.
  # AGORA_TEST_DEPLOYMENT=1 marks this deployment as a test one: the only thing that lets the test-only seeding command
  # (matching/devseed.py, e2e.sh matching-network) run when AGORA_ENV=production. Never set it anywhere else.
  for kv in AGORA_SEAL_ALLOW_SELF_ATTESTED=true AGORA_PUSH_DISABLED=true AGORA_INTEGRATIONS_LIVE=1 AGORA_WORKSPACES_ACCESS=public AGORA_KEY_SERVICE=local_file AGORA_KEY_DIR=/app/.cache/agora-keys \
            AGORA_MATCHING_RANKER=network AGORA_TEST_DEPLOYMENT=1 AGORA_TERMS_REQUIRED=0; do
    k="${kv%%=*}"; if grep -q "^$k=" "$f"; then sed -i "s|^$k=.*|$kv|" "$f"; else echo "$kv" >>"$f"; fi
  done
done
# Caddyfile for this server: drop the ACME e-mail (optional for Let's Encrypt), send the bare domain to the app.
grep -v 'email {\$ACME_EMAIL}' caddy/Caddyfile >deploy/test-server/Caddyfile.test
printf '\n{$DOMAIN} {\n\tredir https://app.{$DOMAIN}{uri}\n}\n' >>deploy/test-server/Caddyfile.test
echo "test-server .env ready for $domain"
# Real secure analysis sandbox (compose.sandbox.yml): job keys, remote-executor settings, and the sandbox features off
# the accepted-fakes list. Load the job image after exec-docker is up: deploy/test-server/sandbox-setup.sh image
deploy/test-server/sandbox-setup.sh env
