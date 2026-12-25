#!/usr/bin/env bash
# Test server only: apply infra/keycloak/CHANGES-security.md to the running realm (idempotent) and wire the API's
# Keycloak service-account client (agora-security) plus Web Push keys into infra/.env. Secrets never printed.
set -euo pipefail
cd "$(dirname "$0")/../.."
kc() { sudo docker exec agora-keycloak-1 /opt/keycloak/bin/kcadm.sh "$@"; }
envset() { grep -q "^$1=" .env && sudo sed -i "s|^$1=.*|$1=$2|" .env || echo "$1=$2" | sudo tee -a .env >/dev/null; }
kc config credentials --server http://localhost:8080 --realm master \
  --user "$(sudo sed -n 's/^KC_ADMIN_USER=//p' .env)" --password "$(sudo sed -n 's/^KC_ADMIN_PASSWORD=//p' .env)" >/dev/null
R=agora; F=authentication/flows/agora-member-otp/executions
exid() { kc get $F -r $R | python3 -c "import sys,json;print(next((e['id'] for e in json.load(sys.stdin) if e.get('providerId')=='$1'),''))"; }
kc update $F -r $R -b "{\"id\":\"$(exid auth-otp-form)\",\"requirement\":\"ALTERNATIVE\"}"
for P in webauthn-authenticator auth-recovery-authn-code-form; do
  [ -z "$(exid $P)" ] && kc create $F/execution -r $R -s provider=$P >/dev/null
  kc update $F -r $R -b "{\"id\":\"$(exid $P)\",\"requirement\":\"ALTERNATIVE\"}"
done
# conditions first, then the three alternatives (raise each condition to the top)
for i in 1 2 3 4 5 6; do
  first="$(kc get $F -r $R | python3 -c 'import sys,json;e=json.load(sys.stdin);bad=[x["id"] for i,x in enumerate(e) if x.get("providerId","").startswith("conditional-") and any(not y.get("providerId","").startswith("conditional-") for y in e[:i])];print(bad[0] if bad else "")')"
  [ -z "$first" ] && break
  kc create "authentication/executions/$first/raise-priority" -r $R >/dev/null 2>&1 || break
done
echo "member subflow: $(kc get $F -r $R | python3 -c 'import sys,json;print([(e.get("providerId") or e.get("displayName"),e["requirement"]) for e in json.load(sys.stdin)])')"
# Realm mail: the import reads SMTP_AUTH only once; keep the running realm in step with .env (a relay without a
# login, like the mail catcher, fails every password-reset mail with "Password based SMTP connect failed").
# The founder 2026-12-10: two-step sign-in is REQUIRED for every member. New accounts get "set up an authenticator app"
# at first sign-in (CONFIGURE_TOTP default action); existing members without one get it added now. Test-server walk
# accounts (weblive-*, e2e-*, persona-*) are exempt so the automated walks can sign in (e2e.sh clears it for them).
kc get users -r $R --fields id,username,requiredActions -l 100000 | python3 -c '
import json, sys
for u in json.load(sys.stdin):
    if u["username"].startswith(("weblive-", "e2e-", "persona-", "service-account-")) or "CONFIGURE_TOTP" in u.get("requiredActions", []):
        continue
    print(u["id"], " ".join(u.get("requiredActions", [])))' | while read -r uid acts; do
  has_otp="$(kc get users/$uid/credentials -r $R | python3 -c 'import json,sys;print(any(c.get("type") in ("otp","webauthn","webauthn-passwordless") for c in json.load(sys.stdin)))')"
  [ "$has_otp" = True ] && continue
  body="$(python3 -c 'import json,sys;print(json.dumps({"requiredActions": sys.argv[1].split() + ["CONFIGURE_TOTP"]}))' "$acts")"
  kc update users/$uid -r $R -b "$body"
done
# Pen test 2026-12-10 (finding 1): lock an account for a while after 5 failed passwords (was 30).
kc update realms/$R -s bruteForceProtected=true -s failureFactor=5 -s waitIncrementSeconds=60 -s maxFailureWaitSeconds=900
# The whole smtpServer map is sent: setting one key with -s replaces the map and drops host/port/from.
smtp_auth="$(sudo sed -n 's/^SMTP_AUTH=//p' .env)"
if [ -n "$smtp_auth" ]; then
  ev() { sudo sed -n "s/^$1=//p" .env; }
  python3 - "$(ev SMTP_HOST)" "$(ev SMTP_PORT)" "$(ev SMTP_FROM)" "$smtp_auth" "$(ev SMTP_USER)" "$(ev SMTP_PASSWORD)" >/tmp/agora-smtp.json <<'PY'
import json, sys
host, port, frm, auth, user, pw = sys.argv[1:7]
s = {"host": host, "port": port, "from": frm, "auth": auth, "ssl": "true" if port == "465" else "false",
     "starttls": "false" if auth == "false" or port == "465" else "true"}  # port 465 = implicit TLS
if auth != "false":
    s.update(user=user, password=pw)
print(json.dumps({"smtpServer": s}))
PY
  sudo docker cp /tmp/agora-smtp.json agora-keycloak-1:/tmp/agora-smtp.json && rm -f /tmp/agora-smtp.json
  kc update realms/$R -f /tmp/agora-smtp.json
fi
kc create authentication/register-required-action -r $R -s providerId=webauthn-register-passwordless -s "name=Webauthn Register Passwordless" 2>/dev/null || true
kc create authentication/register-required-action -r $R -s providerId=CONFIGURE_RECOVERY_AUTHN_CODES -s "name=Recovery Authentication Codes" 2>/dev/null || true
for A in CONFIGURE_TOTP webauthn-register webauthn-register-passwordless CONFIGURE_RECOVERY_AUTHN_CODES UPDATE_PASSWORD; do
  d=false; [ "$A" = CONFIGURE_TOTP ] && d=true  # two-step sign-in required for members (the founder 2026-12-10)
  kc update authentication/required-actions/$A -r $R -s enabled=true -s defaultAction=$d 2>/dev/null || echo "required action $A: not registered here (skipped)"
done
kc update realms/$R -b '{"webAuthnPolicyPasswordlessRpEntityName":"Agora","webAuthnPolicyPasswordlessSignatureAlgorithms":["ES256","RS256"],
  "webAuthnPolicyPasswordlessUserVerificationRequirement":"required","webAuthnPolicyPasswordlessRequireResidentKey":"Yes",
  "webAuthnPolicyPasswordlessAttestationConveyancePreference":"none","webAuthnPolicyPasswordlessAvoidSameAuthenticatorRegister":true,
  "webAuthnPolicyPasswordlessPasskeysEnabled":true}'
# Members sign in through the browser flow only: no client of this realm takes a password directly, the built-in
# admin-cli included. The master realm's admin-cli (staff scripts, kcadm) is another client and stays as it is.
kc get clients -r $R --fields id,clientId,directAccessGrantsEnabled -l 1000 | python3 -c '
import json, sys
for c in json.load(sys.stdin):
    if c.get("directAccessGrantsEnabled"):
        print(c["id"], c["clientId"])' | while read -r id name; do
  kc update clients/$id -r $R -s directAccessGrantsEnabled=false </dev/null && echo "$name: browser sign-in only"
done
# Agora Dusk sign-in pages (infra/keycloak/themes/agora, mounted by docker-compose.yml). The realm import only runs on a
# fresh database, so an existing realm is switched here. Keycloak must have been (re)created with the theme mounted.
kc update realms/$R -s loginTheme=agora
kc update events/config -r $R -b '{"eventsEnabled":true,"eventsExpiration":604800,"eventsListeners":["jboss-logging"],
  "enabledEventTypes":["REGISTER","LOGIN","LOGIN_ERROR","UPDATE_EMAIL","VERIFY_EMAIL","DELETE_ACCOUNT","UPDATE_PROFILE",
  "IDENTITY_PROVIDER_LINK_ACCOUNT","UPDATE_TOTP","REMOVE_TOTP","UPDATE_CREDENTIAL","REMOVE_CREDENTIAL","UPDATE_PASSWORD"]}'
sec="$(sudo sed -n 's/^AGORA_KEYCLOAK_ADMIN_CLIENT_SECRET=//p' .env)"; [ -n "$sec" ] || sec="$(openssl rand -hex 24)"
if [ -z "$(kc get clients -r $R -q clientId=agora-security --fields id | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')" ]; then
  kc create clients -r $R -b "{\"clientId\":\"agora-security\",\"name\":\"Agora API: account security (service account)\",\"enabled\":true,
    \"publicClient\":false,\"standardFlowEnabled\":false,\"directAccessGrantsEnabled\":false,\"serviceAccountsEnabled\":true,\"secret\":\"$sec\"}" >/dev/null
  kc add-roles -r $R --uusername service-account-agora-security --cclientid realm-management --rolename view-users --rolename manage-users
fi
# Keycloak 26.x only accepts admin-API tokens whose audience is the admin API, which the kc-admin-api client scope adds.
# Without it every call is 401 ("Expected audience not available in the token"), found 2026-12-07.
cid="$(kc get clients -r $R -q clientId=agora-security --fields id | python3 -c 'import sys,json;print(json.load(sys.stdin)[0]["id"])')"
# A fresh realm import already made agora-security with KC_AGORA_SECURITY_CLIENT_SECRET, which need not equal the API's
# secret in .env: set it to the API's value every run (found on the 2026-12-09 fresh install: every admin call was 401).
kc update clients/$cid -r $R -s "secret=$sec"
kc add-roles -r $R --uusername service-account-agora-security --cclientid realm-management --rolename view-users --rolename manage-users --rolename view-events 2>/dev/null || true
scope="$(kc get client-scopes -r $R --fields id,name | python3 -c 'import sys,json;print(next((x["id"] for x in json.load(sys.stdin) if x["name"]=="kc-admin-api"),""))')"
[ -n "$scope" ] && kc update clients/$cid/default-client-scopes/$scope -r $R
# remove the master-realm fallback client if an earlier run made it (not needed with the scope above)
old="$(kc get clients -r master -q clientId=agora-security-admin --fields id | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')"
[ -n "$old" ] && kc delete clients/$old -r master
envset AGORA_KEYCLOAK_ADMIN_URL http://keycloak:8080; envset AGORA_KEYCLOAK_ADMIN_CLIENT_SECRET "$sec"
envset AGORA_KEYCLOAK_ADMIN_TOKEN_REALM agora; envset AGORA_KEYCLOAK_ADMIN_CLIENT_ID agora-security
if ! sudo grep -q '^AGORA_WEBPUSH_VAPID_PRIVATE_KEY=.\+' .env; then
  keys="$(sudo docker exec agora-api-1 python -c 'import base64
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization as s
k=ec.generate_private_key(ec.SECP256R1()); b=lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()
print(b(k.private_numbers().private_value.to_bytes(32,"big")), b(k.public_key().public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint)))')"
  envset AGORA_WEBPUSH_VAPID_PRIVATE_KEY "${keys% *}"; envset AGORA_WEBPUSH_VAPID_PUBLIC_KEY "${keys#* }"
  envset AGORA_WEBPUSH_SUBJECT "https://$(sudo sed -n 's/^AGORA_HOST_PREFIX=//p' .env | tail -1)app.$(sudo sed -n 's/^DOMAIN=//p' .env)"
fi
echo "security realm steps applied; API env set (values not shown)"
