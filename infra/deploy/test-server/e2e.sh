#!/usr/bin/env bash
# Test server only: run a live browser walk (web/e2e/<name>.live.mjs) on the server itself against the public URLs,
# in the official Playwright image. Each run signs up two FRESH Keycloak members (e2e-<run>-ada/-bea, random password
# kept only in this process), so every walk starts from a new account. Screenshots: /opt/agora/e2e-shots.
# Usage: e2e.sh [matching-network|mvp|screens|forms|escrow|sweep|video|personas|questions|core|...]
# personas: six fresh persona-<run>-<role> users instead (adult, adult2, kid, stranger, teen, quit; none has the
# agora-member role), and the walk joins the app network to read the test mail catcher (password reset mail).
set -euo pipefail
cd "$(dirname "$0")/../.."
domain="$(sudo sed -n 's/^DOMAIN=//p' .env)"; which="${1:-mvp}"; KC="https://id.$domain"
run="$(date +%s | tail -c 6)"; pw="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
tok="$(curl -sf "$KC/realms/master/protocol/openid-connect/token" -d grant_type=password -d client_id=admin-cli \
  --data-urlencode "username=$(sudo sed -n 's/^KC_ADMIN_USER=//p' .env)" \
  --data-urlencode "password=$(sudo sed -n 's/^KC_ADMIN_PASSWORD=//p' .env)" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')"
prefix="e2e-$run"; who_list="ada:Ada:Lovelace bea:Bea:Okafor cy:Cy:Tanaka"
if [ "$which" = matching-network ]; then  # six members: the seeded community (matching/devseed.py), viewer = ada
  who_list="ada:Ada:Lovelace bea:Bea:Okafor cy:Cy:Tanaka dee:Dee:Mbeki eli:Eli:Novak fay:Fay:Haddad"
fi
if [ "$which" = personas ]; then
  prefix="persona-$run"; who_list="adult:Ada:Persona$run adult2:Bo:Persona$run kid:Kit:Persona$run stranger:Sam:Persona$run teen:Tea:Persona$run quit:Quinn:Persona$run"
fi
for who in $who_list; do
  IFS=: read -r u first last <<<"$who"
  curl -sf -o /dev/null -X POST -H "Authorization: Bearer $tok" -H "Content-Type: application/json" "$KC/admin/realms/agora/users" \
    --data "{\"username\":\"$prefix-$u\",\"email\":\"$prefix-$u@$domain\",\"emailVerified\":true,\"enabled\":true,
    \"firstName\":\"$first\",\"lastName\":\"$last\",\"credentials\":[{\"type\":\"password\",\"value\":\"$pw\",\"temporary\":false}]}"  # Members must set up two-step sign-in (security-realm.sh); the automated walk accounts are exempt on this server.
  uid="$(curl -sf -H "Authorization: Bearer $tok" "$KC/admin/realms/agora/users?exact=true&username=$prefix-$u" | python3 -c 'import sys,json;print(json.load(sys.stdin)[0]["id"])')"
  curl -sf -o /dev/null -X PUT -H "Authorization: Bearer $tok" -H "Content-Type: application/json" "$KC/admin/realms/agora/users/$uid" --data '{"requiredActions":[]}'
done
PWV=1.57.0
if [ "$which" = sweep ]; then  # GET routes without path parameters, read from the running API
  sudo docker exec agora-api-1 python -c 'import json
from agora.main import app
paths = app.openapi()["paths"]
print(json.dumps(sorted(p[3:] for p, ops in paths.items() if "get" in ops and p.startswith("/v1/") and "{" not in p)))' | sudo tee /opt/agora/web/e2e/routes.json >/dev/null
fi
xr=""; xt=""
if [ "$which" = video ]; then  # an EXPIRED room token (exp 10 min ago) signed with the real secret, for the refusal check
  xr="agora-e2e-expired-$run"
  xt="$(sudo docker exec -e XR="$xr" agora-api-1 python -c 'import os,time,jwt
n=int(time.time()); print(jwt.encode({"aud":"jitsi","iss":os.environ.get("AGORA_JITSI_APP_ID") or "agora","sub":"meet.jitsi",
"room":os.environ["XR"],"iat":n-1800,"nbf":n-1800,"exp":n-600,"context":{"user":{"id":"e2e-expired","name":"Expired"}}},
os.environ["AGORA_JITSI_APP_SECRET"],algorithm="HS256"))')"
fi
mkdir -p /opt/agora/e2e-shots
extra=()
if [ "$which" = escrow ]; then  # people's own wallets and the card processor's webhook: scripts/live_escrow_helper.py as
  # an HTTP service in the API image next to the API (regtest node, stripe-mock; compose.money.yml, money.sh)
  sudo docker rm -f agora-e2e-helper >/dev/null 2>&1 || true
  deploy/test-server/dc --profile all run -d --rm --no-deps --name agora-e2e-helper -e LIVE_ESCROW_STATE=/tmp/escrow-e2e \
    -v /opt/agora/scripts/live_escrow_helper.py:/helper.py:ro api python /helper.py serve 8099 >/dev/null
  trap 'sudo docker rm -f agora-e2e-helper >/dev/null 2>&1 || true' EXIT
  extra=(--network agora_app -e LIVE_ESCROW_HELPER_URL=http://agora-e2e-helper:8099)
fi
if [ "$which" = personas ]; then  # the test mail catcher (Keycloak's SMTP on this server) for the password-reset mail
  # The walk checks the teen persona against the server's minimum age (AGORA_MIN_AGE in .env; unset = 18).
  min_age="$(sudo sed -n 's/^AGORA_MIN_AGE=//p' .env)"
  extra=(--network agora_app -e AGORA_LIVE_MAILPIT=http://mailpit:8025 -e AGORA_LIVE_PERSONA_PREFIX="$prefix"
    -e AGORA_WALK_MIN_AGE="${min_age:-18}")
fi
if [ "$which" = questions ]; then  # stand-in for Agora staff on the review page (needs a staff account with two-step
  # sign-in): approve the walk's own pending communities (walk-*) while the walk waits, for up to 4 minutes
  ( for _ in $(seq 80); do sleep 3; sudo docker exec agora-api-1 python -c 'from agora.main import load_modules
load_modules()  # registers the event handlers of every module, so the approval notification is delivered
from agora.core.db import session_factory
from agora.modules.questions import communities as c
s = session_factory()()
for x in c.queue(s, "pending"):
    if x.slug.startswith("walk-"):
        c.review(s, "e2e-staff", x.slug, True, "Approved by the live walk")
s.commit()' >/dev/null 2>&1 || true; done ) &
  approver=$!; trap 'kill $approver 2>/dev/null || true' EXIT
fi
run_walk() {  # $1.. = extra `docker run` arguments (stage / seeded roles)
  local stage=("$@")
sudo docker run --rm --ipc=host "${extra[@]}" "${stage[@]}" -v /opt/agora/web/e2e:/e2e:ro -v /opt/agora/e2e-shots:/shots \
  -e AGORA_LIVE_WEB_URL="https://app.$domain" -e AGORA_LIVE_API_URL="https://api.$domain" \
  -e AGORA_LIVE_KEYCLOAK_URL="$KC" -e AGORA_LIVE_CHAT_HOST="chat.$domain" -e AGORA_LIVE_SOCIAL_HOST="social.$domain" \
  -e AGORA_LIVE_WEB_PASSWORD="$pw" -e AGORA_LIVE_ADA="e2e-$run-ada" -e AGORA_LIVE_BEA="e2e-$run-bea" -e AGORA_LIVE_CY="e2e-$run-cy" -e AGORA_LIVE_WEB_SHOTS=/shots -e AGORA_LIVE_ROUTES=/w/routes.json \
  -e AGORA_LIVE_JITSI_EXPIRED="$xt" -e AGORA_LIVE_JITSI_EXPIRED_ROOM="$xr" \
  mcr.microsoft.com/playwright:v$PWV-noble sh -c "mkdir -p /w && cd /w && npm i -s playwright@$PWV >/dev/null 2>&1 && cp /e2e/*.mjs /e2e/*.json /w/ 2>/dev/null; true && node /w/$which.live.mjs"
}
if [ "$which" = matching-network ]; then
  # Test-only seeding (matching/devseed.py) inside the api container: stage 1 signs the members in (creates their
  # Agora accounts, age check), the seed writes the synthetic community, stage 2 walks Discover, --remove undoes it.
  # The seed needs AGORA_TEST_DEPLOYMENT=1 in the api env (setup.sh writes it) and refuses otherwise.
  seed() { sudo docker exec -e AGORA_ALLOW_DEV_SEED=1 agora-api-1 python -m agora.modules.matching.devseed "$@"; }
  accounts="$prefix-ada,$prefix-bea,$prefix-cy,$prefix-dee,$prefix-eli,$prefix-fay"
  run_walk -e AGORA_LIVE_STAGE=signin -e AGORA_LIVE_MEMBERS="$accounts"
  trap 'seed --remove >/dev/null 2>&1 || true' EXIT
  roles="$(seed --accounts "$accounts" | tee /dev/stderr | sed -n 's/^ROLES //p')"
  [ -n "$roles" ]
  rc=0; run_walk -e AGORA_LIVE_STAGE=walk -e AGORA_LIVE_MEMBERS="$accounts" -e AGORA_LIVE_SEED_ROLES="$roles" || rc=$?
  seed --remove
  trap - EXIT
  exit "$rc"
fi
run_walk
