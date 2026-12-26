#!/usr/bin/env bash
# Install Agora's launch core on one small server (2 CPUs, 8 GB). Idempotent: run it again after changing a setting or to
# repair. New code goes in with update.sh, which backs up first and goes back by itself when something fails.
# Usage, as a user who can run docker:   infra/deploy/small-server/install.sh <domain>
#   <domain>: Agora's base name, e.g. agora.example.com. Members use app.<domain>; the phone app and the website talk
#   to api.<domain>, id.<domain> (sign-in), chat.<domain>, social.<domain> (feed) and media.<domain>.
#   AGORA_HOST_PREFIX=agora- with <domain> example.com gives agora-app.example.com, agora-api.example.com, ... instead:
#   every name one level under the zone (what a free Cloudflare certificate covers). The bare domain is then not served.
# Ingress (set before the first run, kept in infra/.env):
#   AGORA_INGRESS=direct (default): the server has a public address; DNS for <domain> and *.<domain> points at it,
#       ports 80 and 443 (tcp) are open, and Caddy gets the certificates itself.
#   AGORA_INGRESS=tunnel: a Cloudflare tunnel sends app./api./id./chat./social./media.<domain> (and <domain>) to
#       http://127.0.0.1:${AGORA_TUNNEL_PORT:-8480}. cloudflared runs on this host. (If it runs as a container on the
#       edge network instead: AGORA_TUNNEL_CONTAINER_IP=<its fixed address there>, so visitors' addresses are believed.)
# Sign-up (AGORA_SIGNUP=open, the default): anyone can create an account with e-mail and password on the sign-in page.
#   AGORA_SIGNUP=invite: only accounts made with accounts.sh. Real e-mail: set SMTP_HOST/SMTP_PORT/SMTP_USER/
#   SMTP_PASSWORD/SMTP_FROM in infra/.env (README.md); until then mail is caught on the server and e-mail
#   confirmation stays off so people can still sign up.
# Backups: set BACKUP_AGE_RECIPIENTS and the BACKUP_S3_* values in infra/.env (README.md, Backups) and run this again.
# Secrets are generated here, on the server, into infra/.env (mode 600). Nothing secret is printed.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE/../.."   # infra/
domain="${1:?usage: install.sh <domain>   (e.g. agora.example.com)}"
[[ "$domain" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || { echo "not a domain name: $domain" >&2; exit 1; }
DC=("$HERE/dc")
at=start; say() { at="$*"; printf '\n== %s\n' "$*"; }
# Never end without a word: which part, and that trying again is safe.
trap 'rc=$?; echo "INSTALL STOPPED in the part \"$at\" (exit $rc). Running install.sh again is safe: it goes on from what is there." >&2' ERR
need() { command -v "$1" >/dev/null || { echo "missing: $1 ($2)" >&2; exit 1; }; }
need docker "Docker Engine 24 or newer"; need openssl "openssl"; need python3 "python3"; need curl "curl"
docker compose version >/dev/null 2>&1 || { echo "missing: the docker compose v2 plugin" >&2; exit 1; }

say "checks"
mem_kb="$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)"
[ "${mem_kb:-0}" -lt 7500000 ] && echo "WARNING: $((mem_kb / 1024)) MiB of memory. This set is sized for 8 GB."
swap_kb="$(awk '/SwapTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)"
[ "${swap_kb:-0}" -lt 2000000 ] && echo "WARNING: less than 2 GB of swap: building an update here can run out of memory. README.md, Install, has the four commands."
disk_kb="$(df -Pk /var/lib/docker 2>/dev/null | awk 'NR==2 {print $4}')"
[ -n "$disk_kb" ] && [ "$disk_kb" -lt 25000000 ] && echo "WARNING: $((disk_kb / 1048576)) GiB free for Docker; images and data need about 25 GiB."

say "settings (infra/.env; values never printed)"
[[ -f .env ]] || ./scripts/gen-secrets.sh >/dev/null
./scripts/gen-secrets.sh >/dev/null   # adds settings new since the last run; keeps every existing value
chmod 600 .env
get() { sed -n "s/^$1=//p" "${2:-.env}" | tail -1; }
# Moved into place whole: a full disk or a restart in the middle must not leave half a file of secrets.
set_kv() { local f="$1" k="$2" v="$3" tmp; [ -e "$f" ] || (umask 077; : >"$f"); tmp="$(mktemp "$(dirname "$f")/.env.XXXXXX")"
  awk -v k="$k" -v v="$v" 'BEGIN{d=0} index($0, k "=") == 1 {if(!d) print k "=" v; d=1; next} {print} END{if(!d) print k "=" v}' "$f" >"$tmp"
  chmod --reference="$f" "$tmp"; chown --reference="$f" "$tmp" 2>/dev/null || true; mv -f "$tmp" "$f"; }
ingress="${AGORA_INGRESS:-$(get AGORA_INGRESS)}"; ingress="${ingress:-direct}"
[[ "$ingress" =~ ^(direct|tunnel)$ ]] || { echo "AGORA_INGRESS must be direct or tunnel" >&2; exit 1; }
signup="${AGORA_SIGNUP:-$(get AGORA_SIGNUP)}"; signup="${signup:-open}"
prefix="${AGORA_HOST_PREFIX-$(get AGORA_HOST_PREFIX)}"
[[ "$prefix" =~ ^([a-z0-9][a-z0-9-]*-)?$ ]] || { echo "AGORA_HOST_PREFIX: letters, digits and -, ending in - (e.g. agora-)" >&2; exit 1; }
# Mail domain for the engines' own service accounts and the default sender: never the bare zone when a prefix is set
# (that zone may have real mailboxes).
maildom="$domain"; [ -n "$prefix" ] && maildom="${prefix}app.$domain"
[[ "$signup" =~ ^(open|invite)$ ]] || { echo "AGORA_SIGNUP must be open or invite" >&2; exit 1; }
for kv in "DOMAIN=$domain" "AGORA_HOST_PREFIX=$prefix" "AGORA_MAIL_DOMAIN=$maildom" PUBLIC_SCHEME=https "AGORA_INGRESS=$ingress" "AGORA_SIGNUP=$signup" \
          AGORA_EMBEDDING_MODEL= AGORA_MIN_AGE=18 "ZULIP_ADMIN_EMAIL=admin@$maildom" \
          "AGORA_ADMISSION_MODE=$([ "$signup" = open ] && echo open || echo invite)" \
          "AGORA_ALLOW_FAKE_PROVIDERS=llm,embeddings,escrow_card,escrow_chain,payments_card,payments_crypto,neutralground,travelinganalysis,score,referee,publishing_zenodo,publishing_doi,publishing_orcid,ftlabs,lookthenpay,escrow_stablecoin,labrefs_orcid,coopmodel,outsidetesters,workspace_storage,workspace_mesh,integrations,rosetta"; do
  set_kv .env "${kv%%=*}" "${kv#*=}"
done
# Which version this is, for the staff release page (empty from a zip: "unknown").
set_kv .env AGORA_RELEASE_SHA "$(git -c safe.directory='*' -C .. rev-parse HEAD 2>/dev/null || true)"
[ -n "${AGORA_TEST_LOGINS:-}" ] && set_kv .env AGORA_TEST_LOGINS "$AGORA_TEST_LOGINS"  # usernames for accounts.sh
[ -n "$(get ANTHROPIC_API_KEY)" ] && set_kv .env AGORA_ALLOW_FAKE_PROVIDERS "$(get AGORA_ALLOW_FAKE_PROVIDERS | sed 's/^llm,//')"
# Mail: keep a real relay once it is set; otherwise everything goes to the on-server catcher.
smtp="$(get SMTP_HOST)"
if [ -z "$smtp" ] || [ "$smtp" = mailpit ] || [ "$smtp" = "$(get SMTP_HOST .env.example)" ]; then
  for kv in SMTP_HOST=mailpit SMTP_PORT=1025 SMTP_USER= SMTP_PASSWORD= SMTP_AUTH=false "SMTP_FROM=no-reply@$maildom"; do
    set_kv .env "${kv%%=*}" "${kv#*=}"; done
else
  # The catcher's "no login" must not stay once the owner sets a relay with one: every mail would be refused, and with
  # e-mail confirmation on nobody could finish signing up.
  set_kv .env SMTP_AUTH "$([ -n "$(get SMTP_USER)" ] && echo true || echo false)"
fi
mkdir -p env
for f in env/api-transitional.env env/worker-transitional.env; do
  for kv in AGORA_PUSH_DISABLED=true AGORA_SEAL_ALLOW_SELF_ATTESTED=true AGORA_KEY_SERVICE=local_file \
            AGORA_KEY_DIR=/app/.cache/agora-keys AGORA_TERMS_REQUIRED=0; do set_kv "$f" "${kv%%=*}" "${kv#*=}"; done
  chmod 600 "$f"
done
tls=True; { [ "$(get SMTP_HOST)" = mailpit ] || [ "$(get SMTP_PORT)" = 465 ]; } && tls=False
set_kv .env AGORA_ZULIP_EMAIL_USE_TLS "$tls"
echo "names ${prefix}app.$domain, ${prefix}api.$domain, ...; ingress $ingress, sign-up $signup, mail $( [ "$(get SMTP_HOST)" = mailpit ] && echo 'caught on this server' || echo 'real relay')"

say "files the proxies read"
python3 "$HERE/make-caddyfile.py" caddy/Caddyfile "$HERE/Caddyfile.small" $([ "$ingress" = tunnel ] && echo --tunnel) $([ -n "$prefix" ] && echo --prefixed)
bash branding/scripts/build-edge.sh >/dev/null

say "images"
# A file is loaded once: running this again later must not put old images back over newer ones (update.sh builds those).
images=""; [ ! -f "$HERE/agora-images.tar.gz" ] || images="$(cksum <"$HERE/agora-images.tar.gz")"
if [ -n "$images" ] && [ "$images" != "$(cat "$HERE/.images-loaded" 2>/dev/null)" ]; then
  echo "loading the prebuilt Agora images"; gunzip -c "$HERE/agora-images.tar.gz" | docker load >/dev/null
  echo "$images" >"$HERE/.images-loaded"
elif ! docker image inspect agora/api:small agora/web:small >/dev/null 2>&1; then
  echo "no prebuilt images: building them here (about 20-30 minutes on 2 CPUs)"; "${DC[@]}" build migrate web
fi
"${DC[@]}" pull --quiet --ignore-buildable 2>/dev/null || "${DC[@]}" pull --quiet --ignore-pull-failures || true

if [ "$ingress" = tunnel ]; then
  # Where the tunnel's connections come from, as Caddy sees them: the edge network's gateway for cloudflared on this
  # host. Only that address may name the visitor (make-caddyfile.py). Docker picks it, so it is looked up, not assumed.
  "${DC[@]}" create caddy >/dev/null 2>&1 || true
  peer="${AGORA_TUNNEL_CONTAINER_IP:-$(get AGORA_TUNNEL_CONTAINER_IP)}"
  [ -z "$peer" ] || set_kv .env AGORA_TUNNEL_CONTAINER_IP "$peer"
  peer="${peer:-$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' agora_edge 2>/dev/null || true)}"
  if [[ "$peer" =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then set_kv .env AGORA_TUNNEL_PEER "$peer"
  else echo "WARNING: could not find the tunnel's address on the edge network: every visitor will count as one address."; fi
fi

say "feed engine: first-run keys and database"
"${DC[@]}" up -d mastodon-db mastodon-redis
if [ -z "$(get MASTODON_VAPID_PRIVATE_KEY)" ]; then
  "${DC[@]}" run --rm --no-deps -T mastodon-web bundle exec rails mastodon:webpush:generate_vapid_key 2>/dev/null \
    | tr -d '\r' | while IFS='=' read -r k v; do
        case "$k" in VAPID_PRIVATE_KEY|VAPID_PUBLIC_KEY) set_kv .env "MASTODON_$k" "$v";; esac; done
  [ -n "$(get MASTODON_VAPID_PRIVATE_KEY)" ] || { echo "could not make the feed engine's push keys" >&2; exit 1; }
fi
for i in $(seq 30); do "${DC[@]}" exec -T mastodon-db pg_isready -q >/dev/null 2>&1 && break; sleep 3; done
"${DC[@]}" run --rm -T mastodon-web bundle exec rails db:prepare >/dev/null

wait_healthy() {  # wait_healthy <seconds> [services to leave out...]
  local until=$(( $(date +%s) + $1 )); shift; local skip=" $* "
  while :; do
    bad="$("${DC[@]}" ps --format '{{.Service}} {{.Health}}' | awk -v skip="$skip" 'index(skip, " " $1 " ") == 0 && $2 != "" && $2 != "healthy"')"
    [ -z "$bad" ] && return 0; [ "$(date +%s)" -ge "$until" ] && { echo "not healthy yet:"; echo "$bad"; return 1; }; sleep 5
  done
}
say "start (the chat engine takes 3-5 minutes the first time)"
"${DC[@]}" up -d --remove-orphans || { echo "The start failed. The last lines of the database upgrade:"; "${DC[@]}" logs --no-log-prefix --tail 5 migrate; exit 1; } >&2
# The API refuses to start until the feed engine's app keys exist (engines.sh writes them), so on a first run it
# restarts until then: wait for everything else here.
wait_healthy 900 api worker || true

say "engines: media storage, feed and chat service accounts, branding"
"$HERE/engines.sh"

# The next two parts talk to the sign-in service, which can take minutes to start on 2 CPUs.
wait_healthy 600 || true

say "sign-in service: security settings, the API's account-admin client (deletion, sign-out), web push keys"
# Shared with the test server. It calls sudo; as root without sudo installed, run its commands directly.
if command -v sudo >/dev/null 2>&1; then "$HERE/../test-server/security-realm.sh"
else sudo() { "$@"; }; export -f sudo; "$HERE/../test-server/security-realm.sh"; fi

say "sign-in service: sign-up, e-mail, limits, test logins"
"$HERE/accounts.sh"
# security-realm.sh wrote the account-admin client's settings into .env: restart the API and worker to read them.
"${DC[@]}" up -d --force-recreate api worker
wait_healthy 300 || true

if [ -z "${AGORA_SKIP_BACKUP_SETUP:-}" ]; then
  say "backups"
  if [ -n "$(get BACKUP_AGE_RECIPIENTS)" ]; then
    root=(); [ "$(id -u)" = 0 ] || root=(sudo)
    ${root[@]+"${root[@]}"} "$HERE/backup.sh" setup || echo "WARNING: BACKUPS ARE NOT WORKING (above)."
  else
    echo "WARNING: NO BACKUPS. Everything members write is lost if this server is. Set them up before real people join:"
    echo "         README.md, Backups (a recovery key, a bucket, five lines in infra/.env, then run this again)."
  fi
fi

# Also on a server without backups: the unencrypted copy an update keeps for going back is not there for ever.
root=(); [ "$(id -u)" = 0 ] || root=(sudo)
${root[@]+"${root[@]}"} "$HERE/backup.sh" expire-timer || echo "WARNING: old update copies are not removed by themselves (above)."

if command -v systemctl >/dev/null && [ -d /run/systemd/system ]; then
  root=(); [ "$(id -u)" = 0 ] || root=(sudo)
  if [ -n "$(get HEALTH_PING_URL)" ]; then
    for t in service timer; do sed "s#@INFRA@#$PWD#" "$HERE/systemd/agora-health.$t" | ${root[@]+"${root[@]}"} tee "/etc/systemd/system/agora-health.$t" >/dev/null; done
    ${root[@]+"${root[@]}"} systemctl daemon-reload; ${root[@]+"${root[@]}"} systemctl enable --now agora-health.timer >/dev/null 2>&1
  elif [ -e /etc/systemd/system/agora-health.timer ]; then ${root[@]+"${root[@]}"} systemctl disable --now agora-health.timer >/dev/null 2>&1 || true; fi
fi

say "health"
well=0
for i in $(seq 30); do if "$HERE/health.sh" --services "$domain" >/dev/null 2>&1; then well=1; break; fi; sleep 10; done
"$HERE/health.sh" "$domain" || true
if [ "$well" = 0 ]; then
  echo; echo "INSTALLED, BUT NOT HEALTHY: see FAIL above. Wait five minutes and run $HERE/health.sh; if it still fails, look at" >&2
  echo "$HERE/dc logs --tail 50 <service>. Running install.sh again is safe." >&2; exit 1
fi
echo
echo "Done. Test logins: $HERE/accounts.txt (this server only). Members sign up at https://${prefix}app.$domain"
