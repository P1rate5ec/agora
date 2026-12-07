#!/usr/bin/env bash
# Test server only: after `up`, create the engines' service accounts and tokens and write them into infra/.env,
# then restart api and worker. Idempotent. Usage (from anywhere): infra/deploy/test-server/bootstrap.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
DC=("$HERE/dc")  # base file plus every overlay in this folder
domain="$(sed -n 's/^DOMAIN=//p' .env)"
set_kv() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >>.env; fi; }
apply() { while IFS='=' read -r k v; do [[ "$k" =~ ^[A-Z_]+$ ]] && set_kv "$k" "$v"; done; }

echo "== media storage"
env_of() { sed -n "s/^$1=//p" .env; }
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

echo "== feed engine"
"${DC[@]}" exec -T -e AGORA_DOMAIN="$domain" mastodon-web bin/rails runner - <"$HERE/mastodon-bootstrap.rb" 2>/dev/null \
  | grep -E '^[A-Z_]+=' | apply

echo "== chat engine"
Z=("${DC[@]}" exec -T -u zulip zulip)
for i in $(seq 60); do "${Z[@]}" /home/zulip/deployments/current/manage.py list_realms >/dev/null 2>&1 && break; sleep 10; done
if ! "${Z[@]}" /home/zulip/deployments/current/manage.py list_realms 2>/dev/null | grep -q Agora; then
  "${Z[@]}" sh -c 'head -c 24 /dev/urandom | base64 > /tmp/owner-pw'
  "${Z[@]}" /home/zulip/deployments/current/manage.py create_realm --string-id "" --password-file /tmp/owner-pw \
    --automated "Agora" "chat-owner@$domain" "Agora Owner" >/dev/null
  "${Z[@]}" rm -f /tmp/owner-pw
fi
"${DC[@]}" exec -T -u zulip -e AGORA_DOMAIN="$domain" zulip /home/zulip/deployments/current/manage.py shell \
  <"$HERE/zulip-bootstrap.py" 2>/dev/null | grep -E '^[A-Z_]+=' | apply

echo "== sign-in realm settings for a private test"
# Invite-only while private (pen test M4): members are made with test-accounts.sh, nobody can self-register.
# Master realm (staff only): brute-force lockout and admin event log on (pen test L2).
KC="https://id.$domain"
kctok="$(curl -sf "$KC/realms/master/protocol/openid-connect/token" -d grant_type=password -d client_id=admin-cli \
  --data-urlencode "username=$(env_of KC_ADMIN_USER)" --data-urlencode "password=$(env_of KC_ADMIN_PASSWORD)" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')" || kctok=""
if [ -n "$kctok" ]; then
  kc_put() { curl -sf -o /dev/null -X PUT -H "Authorization: Bearer $kctok" -H "Content-Type: application/json" "$KC/admin/realms/$1" --data "$2"; }
  kc_put agora '{"registrationAllowed":false}' && echo "agora realm: self-registration off"
  # Sign-in providers still on placeholder client ids (ORCID, Google, Apple not registered yet) only show broken buttons:
  # turn them off until real client ids are set (docs/NEEDS_HUMAN.md). Found when the founder could not sign in, 2026-12-06.
  for a in orcid google apple; do
    rep="$(curl -sf -H "Authorization: Bearer $kctok" "$KC/admin/realms/agora/identity-provider/instances/$a" || true)"
    if echo "$rep" | grep -q '"clientId":"PLACEHOLDER"'; then
      echo "$rep" | python3 -c 'import sys,json;d=json.load(sys.stdin);d["enabled"]=False;print(json.dumps(d))' \
        | curl -sf -o /dev/null -X PUT -H "Authorization: Bearer $kctok" -H "Content-Type: application/json" \
          "$KC/admin/realms/agora/identity-provider/instances/$a" --data @- && echo "sign-in provider $a: off (placeholder)"
    fi
  done
  # Third-pass audit A9 on a realm imported before the fix: outside e-mails are not trusted for account linking, and
  # the web client has no localhost redirect. Idempotent (rewrites the same values).
  for a in google apple; do
    rep="$(curl -sf -H "Authorization: Bearer $kctok" "$KC/admin/realms/agora/identity-provider/instances/$a" || true)"
    [ -n "$rep" ] && echo "$rep" | python3 -c 'import sys,json;d=json.load(sys.stdin);d["trustEmail"]=False;print(json.dumps(d))' \
      | curl -sf -o /dev/null -X PUT -H "Authorization: Bearer $kctok" -H "Content-Type: application/json" \
        "$KC/admin/realms/agora/identity-provider/instances/$a" --data @- && echo "sign-in provider $a: e-mail not trusted for linking"
  done
  web="$(curl -sf -H "Authorization: Bearer $kctok" "$KC/admin/realms/agora/clients?clientId=agora-web" || true)"
  wid="$(echo "${web:-[]}" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')"
  if [ -n "$wid" ]; then
    echo "$web" | python3 -c 'import sys,json;c=json.load(sys.stdin)[0]
c["redirectUris"]=[u for u in c.get("redirectUris",[]) if "localhost" not in u]
c["webOrigins"]=[u for u in c.get("webOrigins",[]) if "localhost" not in u];print(json.dumps(c))' \
      | curl -sf -o /dev/null -X PUT -H "Authorization: Bearer $kctok" -H "Content-Type: application/json" \
        "$KC/admin/realms/agora/clients/$wid" --data @- && echo "agora-web: localhost redirects removed"
  fi
  kc_put master '{"bruteForceProtected":true,"adminEventsEnabled":true,"adminEventsDetailsEnabled":false}' && echo "master realm: lockout and admin events on"
else echo "WARN: no Keycloak admin token; realm settings skipped"; fi

echo "== Agora branding on both engines"
cred="$("${DC[@]}" exec -T -u zulip -e AGORA_DOMAIN="$domain" zulip /home/zulip/deployments/current/manage.py shell -c '
import os
from zerver.models import UserProfile
u = UserProfile.objects.get(delivery_email="chat-owner@" + os.environ["AGORA_DOMAIN"], realm__string_id="")
print("CRED", u.delivery_email, u.api_key)' 2>/dev/null | grep '^CRED' || true)"
ZULIP_EMAIL="$(cut -d' ' -f2 <<<"$cred")" ZULIP_API_KEY="$(cut -d' ' -f3 <<<"$cred")" \
  ZULIP_URL="https://chat.$domain" ZULIP_HOST="" ZULIP_CONTAINER=agora-zulip-1 MASTODON_CONTAINER=agora-mastodon-web-1 \
  bash engine-brand/apply.sh >/tmp/agora-brand.log 2>&1 || echo "WARN: branding had errors, see /tmp/agora-brand.log"

"${DC[@]}" --profile all up -d --force-recreate api worker
echo "bootstrap done (tokens written to infra/.env, never printed)"
