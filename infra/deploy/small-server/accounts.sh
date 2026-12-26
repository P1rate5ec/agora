#!/usr/bin/env bash
# Small server: sign-up, e-mail confirmation and limits on the sign-in service, plus test logins. Idempotent.
# Works inside the Keycloak container (kcadm.sh on localhost), so it needs no route to the public address.
# Logins go ONLY to infra/deploy/small-server/accounts.txt on this server (mode 600). Existing logins keep their password.
# Usage: infra/deploy/small-server/accounts.sh [extra usernames...]   (default: AGORA_TEST_LOGINS in infra/.env, else owner tester1 tester2)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
domain="$(sed -n 's/^DOMAIN=//p' .env)"; maildom="$(sed -n 's/^AGORA_MAIL_DOMAIN=//p' .env | tail -1)"; maildom="${maildom:-$domain}"
out="$HERE/accounts.txt"; touch "$out"; chmod 600 "$out"
C="$(docker ps --format '{{.Names}}' | grep -m1 '^agora-keycloak-1$')" || { echo "sign-in service not running" >&2; exit 1; }
kc() { docker exec -i "$C" /opt/keycloak/bin/kcadm.sh "$@"; }
for i in $(seq 60); do
  kc config credentials --server http://localhost:8080 --realm master \
    --user "$(sed -n 's/^KC_ADMIN_USER=//p' .env)" --password "$(sed -n 's/^KC_ADMIN_PASSWORD=//p' .env)" >/dev/null 2>&1 && break
  sleep 5
done
kc get realms/agora --fields realm >/dev/null || { echo "realm agora not found" >&2; exit 1; }
# Sign-up with e-mail and password (AGORA_SIGNUP=open) or accounts made here only (invite). E-mail confirmation is on
# only with a real mail relay: with the on-server catcher nobody could receive the link and sign-up would dead-end.
signup="$(sed -n 's/^AGORA_SIGNUP=//p' .env)"; smtp="$(sed -n 's/^SMTP_HOST=//p' .env)"
reg=false; [ "$signup" = open ] && reg=true
verify=true; [ "$smtp" = mailpit ] && verify=false
kc update realms/agora -s "registrationAllowed=$reg" -s "verifyEmail=$verify" -s resetPasswordAllowed=true \
  -s loginWithEmailAllowed=true -s duplicateEmailsAllowed=false -s bruteForceProtected=true
# Mail the sign-in service sends (confirm e-mail, reset password) goes through the same relay as the rest of Agora.
# The realm file only reads SMTP_* at its first import, so write the whole map again here (one key alone would drop
# the others). Port 465 = implicit TLS. The relay password goes over stdin, never on a command line.
ev() { sed -n "s/^$1=//p" .env | head -1; }
python3 - "$(ev SMTP_HOST)" "$(ev SMTP_PORT)" "$(ev SMTP_FROM)" "$(ev SMTP_AUTH)" "$(ev SMTP_USER)" "$(ev SMTP_PASSWORD)" <<'PY' \
  | kc update realms/agora -f -
import json, sys
host, port, frm, auth, user, pw = sys.argv[1:7]
auth = "false" if auth == "false" or not user else "true"
s = {"host": host, "port": port or "587", "from": frm, "fromDisplayName": "Agora", "auth": auth,
     "ssl": "true" if port == "465" else "false", "starttls": "false" if auth == "false" or port == "465" else "true"}
if auth == "true":
    s.update(user=user, password=pw)
print(json.dumps({"smtpServer": s}))
PY
# Lock an account for a while after 5 wrong passwords, longer each time (pen test 2026-12-10, finding 1).
kc update realms/agora -s failureFactor=5 -s waitIncrementSeconds=60 -s maxFailureWaitSeconds=900
echo "sign-up: $([ $reg = true ] && echo open || echo 'invite only'); e-mail confirmation: $([ $verify = true ] && echo on || echo 'off (no real mail relay yet)')"
# Sign-in buttons for outside providers whose client ids are still placeholders only show broken buttons: off.
for a in orcid google apple; do
  if kc get "identity-provider/instances/$a" -r agora 2>/dev/null | grep -q '"clientId" : "PLACEHOLDER"'; then
    kc update "identity-provider/instances/$a" -r agora -s enabled=false && echo "sign-in provider $a: off (placeholder)"
  fi
done
kc update realms/master -s bruteForceProtected=true >/dev/null
users=("$@"); if [ ${#users[@]} -eq 0 ]; then read -r -a users <<<"$(sed -n 's/^AGORA_TEST_LOGINS=//p' .env | head -1)"; fi
[ ${#users[@]} -eq 0 ] && users=(owner tester1 tester2)
for u in "${users[@]}"; do
  [[ "$u" =~ ^[a-z0-9._-]{2,40}$ ]] || { echo "skip $u (letters, digits, . _ - only)"; continue; }
  if grep -q "^$u " "$out"; then
    # Keep these test logins on plain password sign-in (security-realm.sh adds the authenticator step to everyone).
    id="$(kc get users -r agora -q "username=$u" -q exact=true --fields id | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')"
    [ -n "$id" ] && kc update "users/$id" -r agora -s 'requiredActions=[]' >/dev/null
    echo "kept    $u"; continue
  fi
  pw="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
  if kc create users -r agora -s "username=$u" -s "email=$u@$maildom" -s emailVerified=true -s enabled=true \
       -s "firstName=$u" -s 'lastName=Test' >/dev/null 2>&1; then
    kc set-password -r agora --username "$u" --new-password "$pw" >/dev/null
    # Plain password sign-in for these test logins (no authenticator-app setup at first sign-in), as asked for the
    # founder's own test account on 2026-12-18. Members who sign up later still get the realm's two-step default.
    id="$(kc get users -r agora -q "username=$u" -q exact=true --fields id | python3 -c 'import sys,json;print(json.load(sys.stdin)[0]["id"])')"
    kc update "users/$id" -r agora -s 'requiredActions=[]' >/dev/null
    echo "$u $pw" >>"$out"; echo "created $u"
  else echo "skip    $u (already in the sign-in service; password unchanged, not in accounts.txt)"; fi
done
echo "logins: $out (this server only; never paste them into a chat)"
