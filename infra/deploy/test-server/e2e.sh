#!/usr/bin/env bash
# Test server only: run the live browser walks (web/e2e/*.live.mjs) on the server itself against the public URLs,
# in the official Playwright image. Screenshots go to /opt/agora/e2e-shots. Usage: e2e.sh [mvp|screens|forms|escrow]
set -euo pipefail
cd "$(dirname "$0")/../.."
domain="$(sed -n 's/^DOMAIN=//p' .env)"; which="${1:-mvp}"
pw="$(sudo awk '$1=="weblive-ada"{print $2}' /opt/agora/test-accounts.txt)"
pwb="$(sudo awk '$1=="weblive-bea"{print $2}' /opt/agora/test-accounts.txt)"
[ "$pw" = "$pwb" ] || { echo "weblive-ada and weblive-bea need the same password for the e2e (AGORA_LIVE_WEB_PASSWORD)"; }
PWV=1.57.0
mkdir -p /opt/agora/e2e-shots
sudo docker run --rm --ipc=host -v /opt/agora/web/e2e:/e2e:ro -v /opt/agora/e2e-shots:/shots \
  -e AGORA_LIVE_WEB_URL="https://app.$domain" -e AGORA_LIVE_API_URL="https://api.$domain" \
  -e AGORA_LIVE_KEYCLOAK_URL="https://id.$domain" -e AGORA_LIVE_CHAT_HOST="chat.$domain" \
  -e AGORA_LIVE_SOCIAL_HOST="social.$domain" -e AGORA_LIVE_WEB_PASSWORD="$pw" -e AGORA_LIVE_WEB_SHOTS=/shots \
  mcr.microsoft.com/playwright:v$PWV-noble sh -c "mkdir -p /w && cd /w && npm i -s playwright@$PWV >/dev/null 2>&1 && cp /e2e/$which.live.mjs /w/ && node /w/$which.live.mjs"
