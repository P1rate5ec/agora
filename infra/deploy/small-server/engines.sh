#!/usr/bin/env bash
# Small server: after `up`, create the engines' service accounts and tokens and write them into infra/.env,
# then restart api and worker. Idempotent. Usage: infra/deploy/small-server/engines.sh (install.sh runs it)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
DC=("$HERE/dc")  # shared compose file + the small-server overlay
domain="$(sed -n 's/^DOMAIN=//p' .env)"; prefix="$(sed -n 's/^AGORA_HOST_PREFIX=//p' .env | tail -1)"
maildom="$(sed -n 's/^AGORA_MAIL_DOMAIN=//p' .env | tail -1)"; maildom="${maildom:-$domain}"
set_kv() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >>.env; fi; }
apply() { while IFS='=' read -r k v; do [[ "$k" =~ ^[A-Z_]+$ ]] && set_kv "$k" "$v"; done; }

echo "== media storage"
env_of() { sed -n "s/^$1=//p" .env; }
# Media storage can still be starting right after `up` (a first install once lost this step): wait until it answers.
for i in $(seq 30); do "${DC[@]}" exec -T minio curl -fsS -o /dev/null http://127.0.0.1:9000/minio/health/ready 2>/dev/null && break; sleep 5; done
storage() {
"${DC[@]}" exec -T -e MC_CONFIG_DIR=/tmp/.mc minio sh -euc '
  mc alias set local http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null
  for b in "$0" "$1" zulip-avatars; do mc mb --ignore-existing "local/$b" >/dev/null; done
  mc admin user add local "$2" "$3" >/dev/null
  mc admin policy attach local readwrite --user "$2" >/dev/null 2>&1 || true
  # Anonymous read of objects only (s3:GetObject), never listing: the canned "download" policy also grants
  # s3:ListBucket, which let anyone enumerate every media URL (pen test 2026-12-06).
  printf "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"AWS\":[\"*\"]},\"Action\":[\"s3:GetObject\"],\"Resource\":[\"arn:aws:s3:::%s/*\"]}]}" "$0" >/tmp/.mc/anon.json
  mc anonymous set-json /tmp/.mc/anon.json "local/$0" >/dev/null' \
  "$(env_of MINIO_MASTODON_BUCKET)" "$(env_of MINIO_ZULIP_BUCKET)" "$(env_of MINIO_APP_ACCESS_KEY)" "$(env_of MINIO_APP_SECRET_KEY)"
}
# Everything in it can be done twice, so a client that lost its connection just tries again.
storage || { sleep 10; storage; } || { sleep 30; storage; } || { echo "media storage could not be set up: dc logs --tail 50 minio" >&2; exit 1; }

echo "== feed engine"
"${DC[@]}" exec -T -e AGORA_DOMAIN="$maildom" -e AGORA_API_HOST="${prefix}api.$domain" mastodon-web bin/rails runner - <"$HERE/../test-server/mastodon-bootstrap.rb" 2>/dev/null \
  | grep -E '^[A-Z_]+=' | apply

echo "== chat engine"
Z=("${DC[@]}" exec -T -u zulip zulip)
for i in $(seq 60); do "${Z[@]}" /home/zulip/deployments/current/manage.py list_realms >/dev/null 2>&1 && break; sleep 10; done
if ! "${Z[@]}" /home/zulip/deployments/current/manage.py list_realms 2>/dev/null | grep -q Agora; then
  "${Z[@]}" sh -c 'head -c 24 /dev/urandom | base64 > /tmp/owner-pw'
  "${Z[@]}" /home/zulip/deployments/current/manage.py create_realm --string-id "" --password-file /tmp/owner-pw \
    --automated "Agora" "chat-owner@$maildom" "Agora Owner" >/dev/null
  "${Z[@]}" rm -f /tmp/owner-pw
fi
"${DC[@]}" exec -T -u zulip -e AGORA_DOMAIN="$maildom" zulip /home/zulip/deployments/current/manage.py shell \
  <"$HERE/../test-server/zulip-bootstrap.py" 2>/dev/null | grep -E '^[A-Z_]+=' | apply

echo "== Agora branding on both engines"
cred="$("${DC[@]}" exec -T -u zulip -e AGORA_DOMAIN="$maildom" zulip /home/zulip/deployments/current/manage.py shell -c '
import os
from zerver.models import UserProfile
u = UserProfile.objects.get(delivery_email="chat-owner@" + os.environ["AGORA_DOMAIN"], realm__string_id="")
print("CRED", u.delivery_email, u.api_key)' 2>/dev/null | grep '^CRED' || true)"
brandlog="$(mktemp /tmp/agora-brand.XXXXXX)"  # a new file each time: the last run may have been another user's
ZULIP_EMAIL="$(cut -d' ' -f2 <<<"$cred")" ZULIP_API_KEY="$(cut -d' ' -f3 <<<"$cred")" \
  ZULIP_URL="https://${prefix}chat.$domain" ZULIP_HOST="" ZULIP_CONTAINER=agora-zulip-1 MASTODON_CONTAINER=agora-mastodon-web-1 \
  bash engine-brand/apply.sh >"$brandlog" 2>&1 || echo "WARN: branding had errors, see $brandlog"

"${DC[@]}" up -d --force-recreate api worker
echo "bootstrap done (tokens written to infra/.env, never printed)"
