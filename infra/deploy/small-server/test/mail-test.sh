#!/usr/bin/env bash
# install.sh (with accounts.sh) on a server without and with a mail relay: e-mail confirmation stays off while mail is only
# caught on the server, is switched on once SMTP is set (with its login), and the test logins count as confirmed.
# The real install.sh and accounts.sh run on a copy of infra/; docker, engines.sh, security-realm.sh and health.sh are
# stand-ins that record what they were told. No Docker, no root.
# Usage: infra/deploy/small-server/test/mail-test.sh
set -uo pipefail
infra="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
fails=0
check() { local d="$1"; shift; if "$@"; then echo "PASS  $d"; else echo "FAIL  $d"; tail -n 15 "$work/out"; fails=$((fails + 1)); fi; }

mkdir -p "$work/infra/deploy/test-server" "$work/bin"
cp -R "$infra/.env.example" "$infra/scripts" "$infra/caddy" "$infra/branding" "$infra/env" "$infra/docker-compose.yml" "$work/infra/"
cp -R "$infra/deploy/small-server" "$work/infra/deploy/"
small="$work/infra/deploy/small-server"
rm -f "$work/infra/.env" "$work"/infra/env/*.env "$small/accounts.txt" "$small/agora-images.tar.gz"
for f in "$small/dc" "$small/engines.sh" "$small/health.sh" "$small/backup.sh" "$work/infra/deploy/test-server/security-realm.sh"; do
  printf '#!/bin/sh\nexit 0\n' >"$f"; chmod +x "$f"; done
export STUB="$work" PATH="$work/bin:$PATH"
cat >"$work/bin/docker" <<'X'
#!/usr/bin/env bash
case "$*" in
  ps*) echo agora-keycloak-1 ;;
  exec*"get users -r agora -q"*) echo '[{"id":"u1"}]' ;;
  exec*) echo "$*" >>"$STUB/kc.log"; case "$*" in *"-f -") cat >"$STUB/smtp.json" ;; esac ;;
  *) exit 0 ;;
esac
X
chmod +x "$work/bin/docker"
printf '#!/bin/sh\n"$@"\n' >"$work/bin/sudo"; chmod +x "$work/bin/sudo"
env_file="$work/infra/.env"
install() { : >"$work/kc.log"; bash "$small/install.sh" agora.test >"$work/out" 2>&1; }
# The feed engine's push keys exist already, so that install.sh does not ask the engine for them.
(cd "$work/infra" && ./scripts/gen-secrets.sh >/dev/null) && sed 's/^MASTODON_VAPID_PRIVATE_KEY=.*/MASTODON_VAPID_PRIVATE_KEY=x/' "$env_file" >"$work/e" && cp "$work/e" "$env_file"
grep -q '^MASTODON_VAPID_PRIVATE_KEY=x' "$env_file" || echo MASTODON_VAPID_PRIVATE_KEY=x >>"$env_file"
told() { grep -q -- "$1" "$work/kc.log"; }
relay() { python3 -c 'import json,sys; s=json.load(open(sys.argv[1]))["smtpServer"]; print(s.get(sys.argv[2], ""))' "$work/smtp.json" "$1"; }
put() { grep -v "^$1=" "$env_file" >"$work/e"; echo "$1=$2" >>"$work/e"; cp "$work/e" "$env_file"; }

check "install without mail" install
check "  confirmation off" told "verifyEmail=false"
check "  relay without a login" test "$(relay auth) $(relay host)" = "false mailpit"
check "  test logins made as confirmed" told "create users .*emailVerified=true"

put SMTP_HOST smtp.relay.test; put SMTP_PORT 465; put SMTP_USER agora; put SMTP_PASSWORD not-a-real-one
check "install again with a relay set (existing realm)" install
check "  confirmation on" told "verifyEmail=true"
check "  signs in at the relay although the catcher needed no login" test "$(relay auth) $(relay user) $(relay ssl)" = "true agora true"
check "  test logins stay: no pages to pass first" told "users/u1 .*requiredActions=\[\]"

put SMTP_USER ""; put SMTP_PASSWORD ""
check "a relay that needs no login" install
check "  no login sent" test "$(relay auth)" = false

# A new realm with the relay set from the start: the same.
rm -f "$small/accounts.txt"
put SMTP_USER agora; put SMTP_PASSWORD not-a-real-one
check "first install with a relay" install
check "  logins made as confirmed" grep -q "create users .*emailVerified=true" "$work/kc.log"
check "  confirmation on" told "verifyEmail=true"

[ "$fails" = 0 ] && echo "mail-test: all passed" || { echo "mail-test: $fails FAILED"; exit 1; }
