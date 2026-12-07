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
kc create authentication/register-required-action -r $R -s providerId=webauthn-register-passwordless -s "name=Webauthn Register Passwordless" 2>/dev/null || true
kc create authentication/register-required-action -r $R -s providerId=CONFIGURE_RECOVERY_AUTHN_CODES -s "name=Recovery Authentication Codes" 2>/dev/null || true
for A in CONFIGURE_TOTP webauthn-register webauthn-register-passwordless CONFIGURE_RECOVERY_AUTHN_CODES UPDATE_PASSWORD; do
  kc update authentication/required-actions/$A -r $R -s enabled=true -s defaultAction=false 2>/dev/null || echo "required action $A: not registered here (skipped)"
done
kc update realms/$R -b '{"webAuthnPolicyPasswordlessRpEntityName":"Agora","webAuthnPolicyPasswordlessSignatureAlgorithms":["ES256","RS256"],
  "webAuthnPolicyPasswordlessUserVerificationRequirement":"required","webAuthnPolicyPasswordlessRequireResidentKey":"Yes",
  "webAuthnPolicyPasswordlessAttestationConveyancePreference":"none","webAuthnPolicyPasswordlessAvoidSameAuthenticatorRegister":true,
  "webAuthnPolicyPasswordlessPasskeysEnabled":true}'
kc update events/config -r $R -b '{"eventsEnabled":true,"eventsExpiration":604800,"eventsListeners":["jboss-logging"],
  "enabledEventTypes":["REGISTER","LOGIN","LOGIN_ERROR","UPDATE_EMAIL","VERIFY_EMAIL","DELETE_ACCOUNT","UPDATE_PROFILE",
  "IDENTITY_PROVIDER_LINK_ACCOUNT","UPDATE_TOTP","REMOVE_TOTP","UPDATE_CREDENTIAL","REMOVE_CREDENTIAL","UPDATE_PASSWORD"]}'
sec="$(sudo sed -n 's/^AGORA_KEYCLOAK_ADMIN_CLIENT_SECRET=//p' .env)"; [ -n "$sec" ] || sec="$(openssl rand -hex 24)"
if [ -z "$(kc get clients -r $R -q clientId=agora-security --fields id | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')" ]; then
  kc create clients -r $R -b "{\"clientId\":\"agora-security\",\"name\":\"Agora API: account security (service account)\",\"enabled\":true,
    \"publicClient\":false,\"standardFlowEnabled\":false,\"directAccessGrantsEnabled\":false,\"serviceAccountsEnabled\":true,\"secret\":\"$sec\"}" >/dev/null
  kc add-roles -r $R --uusername service-account-agora-security --cclientid realm-management --rolename view-users --rolename manage-users
fi
# Keycloak 26.8 refused agora-realm service-account tokens on the admin API (401) on this server, so the API uses a
# master-realm client limited to the agora realm's view-users/manage-users roles (CHANGES-security.md).
if [ -z "$(kc get clients -r master -q clientId=agora-security-admin --fields id | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')" ]; then
  kc create clients -r master -b "{\"clientId\":\"agora-security-admin\",\"enabled\":true,\"publicClient\":false,\"serviceAccountsEnabled\":true,
    \"standardFlowEnabled\":false,\"directAccessGrantsEnabled\":false,\"secret\":\"$sec\"}" >/dev/null
  kc add-roles -r master --uusername service-account-agora-security-admin --cclientid agora-realm --rolename view-users --rolename manage-users
fi
envset AGORA_KEYCLOAK_ADMIN_URL http://keycloak:8080; envset AGORA_KEYCLOAK_ADMIN_CLIENT_SECRET "$sec"
envset AGORA_KEYCLOAK_ADMIN_TOKEN_REALM master; envset AGORA_KEYCLOAK_ADMIN_CLIENT_ID agora-security-admin
if ! sudo grep -q '^AGORA_WEBPUSH_VAPID_PRIVATE_KEY=.\+' .env; then
  keys="$(sudo docker exec agora-api-1 python -c 'import base64
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization as s
k=ec.generate_private_key(ec.SECP256R1()); b=lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()
print(b(k.private_numbers().private_value.to_bytes(32,"big")), b(k.public_key().public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint)))')"
  envset AGORA_WEBPUSH_VAPID_PRIVATE_KEY "${keys% *}"; envset AGORA_WEBPUSH_VAPID_PUBLIC_KEY "${keys#* }"
  envset AGORA_WEBPUSH_SUBJECT "https://app.$(sudo sed -n 's/^DOMAIN=//p' .env)"
fi
echo "security realm steps applied; API env set (values not shown)"
