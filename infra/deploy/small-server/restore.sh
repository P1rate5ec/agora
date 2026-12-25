#!/usr/bin/env bash
# Bring Agora back on a fresh server from an encrypted backup (backup.sh). README.md "Restore" goes through it step by step.
#   sudo infra/deploy/small-server/restore.sh <recovery sheet>              restore the newest complete backup and start
#   sudo infra/deploy/small-server/restore.sh <recovery sheet> --list       which backups exist
#   ... --run 20260131T021500Z    another one than the newest
#   ... --drill                   practice: restore everything on a spare server, check it, never contact anybody
#   ... --replace                 this server already has Agora data: delete it first (asks)
# <recovery sheet>: the file you saved from /etc/agora/recovery-sheet.env. The recovery key (AGE-SECRET-KEY-1...) is asked
# for and only kept in memory; AGE_IDENTITY_FILE=<file> reads it from a file instead.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; INFRA="$(cd "$HERE/../.." && pwd)"
die() { echo "$*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }
sheet="${1:-}"; [ -n "$sheet" ] || { sed -n '2,10p' "$0" | cut -c3-; exit 2; }; shift
run=""; drill=0; replace=0; list=0
while [ $# -gt 0 ]; do
  case "$1" in --run) run="${2:?--run needs a backup name (see --list)}"; shift ;; --drill) drill=1 ;; --replace) replace=1 ;; --list) list=1 ;;
    *) die "unknown option $1" ;; esac; shift
done
[ "$(id -u)" = 0 ] || die "run it with sudo"
[ -r "$sheet" ] || die "cannot read the recovery sheet $sheet"
sheet="$(cd "$(dirname "$sheet")" && pwd)/$(basename "$sheet")"
command -v docker >/dev/null && docker compose version >/dev/null 2>&1 || die "install Docker Engine with the compose plugin first"
for t in restic age python3; do
  command -v "$t" >/dev/null || { apt-get install -yq "$t" >/dev/null 2>&1 || { apt-get update -q >/dev/null && apt-get install -yq "$t" >/dev/null; }; } \
    || die "install $t first"
done
unset RESTIC_PASSWORD_FILE; set -a; . "$sheet"; set +a
[ -n "${RESTIC_REPOSITORY:-}" ] && [ -n "${RESTIC_PASSWORD:-}" ] || die "the recovery sheet lacks RESTIC_REPOSITORY or RESTIC_PASSWORD"
export GOMAXPROCS=2

snaps="$(restic snapshots --json)" || die "cannot open the backups: check the recovery sheet (address, keys, password)"
# "<stamp> <tag> <file>" for every part; a backup is complete once it has them all.
parts="$(python3 -c '
import json, re, sys
for s in json.load(sys.stdin) or []:
    p = s["paths"][0]; m = re.search(r"-(\d{8}T\d{6}Z)\.", p)
    if m: print(m.group(1), (s.get("tags") or [""])[0], s["id"], p)' <<<"$snaps")"
need="pg-agora pg-keycloak pg-chat pg-feed vol-agora_zulip-data vol-agora_minio-data config"
complete() { local t; for t in $need; do grep -q "^$1 $t " <<<"$parts" || return 1; done; }
newest=""
for s in $(cut -d' ' -f1 <<<"$parts" | sort -ru); do
  if complete "$s"; then newest="${newest:-$s}"; [ "$list" = 0 ] || echo "$s"; else [ "$list" = 0 ] || echo "$s (incomplete, cannot be used)"; fi
done
[ "$list" = 0 ] || exit 0
run="${run:-$newest}"; [ -n "$run" ] || die "there is no complete backup in $RESTIC_REPOSITORY"
complete "$run" || die "backup $run does not exist or is incomplete (see --list)"
echo "backup to restore: $run (UTC)"

if [ -n "${AGE_IDENTITY_FILE:-}" ]; then identity="$(cat "$AGE_IDENTITY_FILE")"
else printf 'Paste the recovery key (starts with AGE-SECRET-KEY-1; it is not shown) and press Enter: '; read -rs identity; echo; fi
grep -q 'AGE-SECRET-KEY-' <<<"$identity" || die "that is not a recovery key"
fetch() {  # fetch <tag>: the decrypted stream. printf is part of bash: the key never shows in the process list
  local id path; read -r _ _ id path < <(grep "^$run $1 " <<<"$parts" | tail -1)
  restic dump "$id" "$path" | age -d -i <(printf '%s\n' "$identity")
}
say "checking the key on the smallest part"
work="$(mktemp -d)"; chmod 700 "$work"; trap 'rm -rf "$work"' EXIT
fetch config >"$work/config.tar" 2>"$work/err" || die "the recovery key does not open this backup: $(grep -m1 "error" "$work/err" || tail -1 "$work/err")"
grep -qx .env <<<"$(tar -tf "$work/config.tar")" || die "the backup holds no settings file"
echo "ok"

own="label=com.docker.compose.project=agora"
if [ -n "$(docker volume ls -q --filter "$own")$(docker ps -aq --filter "$own")" ]; then
  [ "$replace" = 1 ] || die "This server already has Agora data. Restore on a fresh server, or add --replace to delete what is here first."
  answer="${RESTORE_CONFIRM:-}"
  [ -n "$answer" ] || read -rp "ALL Agora data on THIS server will be deleted. Type 'replace' to go on: " answer
  [ "$answer" = replace ] || die "nothing was changed"
  say "removing what is here"
  # shellcheck disable=SC2046  # lists of ids
  { ids="$(docker ps -aq --filter "$own")"; [ -z "$ids" ] || docker rm -f $ids >/dev/null
    ids="$(docker volume ls -q --filter "$own")"; [ -z "$ids" ] || docker volume rm $ids >/dev/null
    ids="$(docker network ls -q --filter "$own")"; [ -z "$ids" ] || docker network rm $ids >/dev/null; }
fi

say "settings"
[ ! -e "$INFRA/.env" ] || cp -p "$INFRA/.env" "$INFRA/.env.before-restore"
tar --no-same-owner -C "$INFRA" -xf "$work/config.tar"
owner="$(stat -c %u:%g "$INFRA/docker-compose.yml")"
tar -tf "$work/config.tar" | while IFS= read -r f; do chown "$owner" "$INFRA/$f"; chmod 600 "$INFRA/$f"; done
get() { sed -n "s/^$1=//p" "$INFRA/.env" | tail -1; }
domain="$(get DOMAIN)"; echo "Agora at $domain; the backup was made by:"; grep '^code' "$HERE/backup-manifest.txt" 2>/dev/null || true
have="$(cd "$INFRA/.." && git -c safe.directory='*' rev-parse HEAD 2>/dev/null || true)"
if [ -n "$have" ] && ! grep -q "$have" "$HERE/backup-manifest.txt" 2>/dev/null; then
  echo "note: the code here is another version. A newer one upgrades the data as it starts; an OLDER one may not run on it."
fi
DC=("$HERE/dc"); cd "$INFRA"
if [ "$drill" = 1 ]; then
  small=(-f docker-compose.yml -f deploy/small-server/compose.small.yml)
  [ "$(get AGORA_INGRESS)" != tunnel ] || small+=(-f deploy/small-server/compose.tunnel.yml)
  DC=(docker compose "${small[@]}" -f deploy/small-server/compose.drill.yml
      --profile core --profile id --profile proxy --profile chat --profile social --profile media)
fi

say "files (chat engine data, uploaded photos, certificates)"
for vol in zulip-data minio-data caddy-data; do
  grep -q "^$run vol-agora_$vol " <<<"$parts" || continue
  docker volume create --label com.docker.compose.project=agora --label "com.docker.compose.volume=$vol" "agora_$vol" >/dev/null
  fetch "vol-agora_$vol" | tar --numeric-owner -C "$(docker volume inspect -f '{{.Mountpoint}}' "agora_$vol")" -xpf -
  echo "$vol: $(du -sh "$(docker volume inspect -f '{{.Mountpoint}}' "agora_$vol")" | cut -f1)"
done

say "databases"
"${DC[@]}" up -d agora-db zulip-db mastodon-db
# load <service> <tag> <database> <owner>: over TCP on 127.0.0.1, which answers only once the image's first-start steps are done
load() {
  local svc="$1" tag="$2" db="$3" role="$4" i
  for i in $(seq 120); do "${DC[@]}" exec -T "$svc" pg_isready -q -h 127.0.0.1 2>/dev/null && break; sleep 2; done
  "${DC[@]}" exec -T "$svc" sh -euc 'dropdb -U "$POSTGRES_USER" --if-exists --force "$0"; createdb -U "$POSTGRES_USER" -T template0 -O "$1" "$0"' "$db" "$role"
  fetch "$tag" | "${DC[@]}" exec -T "$svc" sh -euc 'exec pg_restore -U "$POSTGRES_USER" --no-owner --role="$1" --exit-on-error -d "$0"' "$db" "$role"
  echo "$db: $("${DC[@]}" exec -T "$svc" sh -c 'psql -U "$POSTGRES_USER" -d "$0" -Atqc "select count(*) from pg_stat_user_tables"' "$db") tables"
}
load agora-db pg-agora "$(get AGORA_DB_NAME)" "$(get AGORA_DB_USER)"
load agora-db pg-keycloak "$(get KC_DB_NAME)" "$(get KC_DB_USER)"
load zulip-db pg-chat zulip zulip
load mastodon-db pg-feed mastodon mastodon

if [ "$drill" = 1 ]; then
  say "drill: starting the services with no way out (up to 10 minutes)"
  if ! docker image inspect agora/api:small agora/web:small >/dev/null 2>&1; then
    if [ -f "$HERE/agora-images.tar.gz" ]; then gunzip -c "$HERE/agora-images.tar.gz" | docker load >/dev/null; else "${DC[@]}" build migrate web; fi
  fi
  "${DC[@]}" up -d agora-redis migrate api keycloak zulip mastodon-web minio
  fail=0
  try() { local d="$1" i; shift; for i in $(seq 60); do if "$@" >/dev/null 2>&1; then echo "PASS  $d"; return; fi; sleep 10; done; echo "FAIL  $d"; fail=1; }
  try "Agora's API answers" "${DC[@]}" exec -T api python -c 'import urllib.request;urllib.request.urlopen("http://127.0.0.1:8000/healthz")'
  try "the sign-in service has the agora realm" "${DC[@]}" exec -T api python -c 'import urllib.request;urllib.request.urlopen("http://keycloak:8080/realms/agora")'
  try "the chat engine has its organization" sh -c '"$@" 2>/dev/null | grep -q Agora' _ "${DC[@]}" exec -T -u zulip zulip /home/zulip/deployments/current/manage.py list_realms
  try "the feed engine answers" "${DC[@]}" exec -T mastodon-web curl -fsS http://127.0.0.1:3000/health
  try "photo storage opens" "${DC[@]}" exec -T minio curl -fsS http://127.0.0.1:9000/minio/health/ready
  n() { "${DC[@]}" exec -T "$1" sh -c 'psql -U "$POSTGRES_USER" -d "$0" -Atqc "$1"' "$2" "$3"; }
  echo; echo "What came back (compare with what you expect):"
  echo "  members           $(n agora-db "$(get AGORA_DB_NAME)" 'select count(*) from users where not is_agent')"
  echo "  sign-in accounts  $(n agora-db "$(get KC_DB_NAME)" "select count(*) from user_entity u join realm r on r.id=u.realm_id where r.name='agora' and u.service_account_client_link is null")"
  echo "  chat messages     $(n zulip-db zulip 'select count(*) from zulip.zerver_message')"
  echo "  feed posts        $(n mastodon-db mastodon 'select count(*) from statuses where deleted_at is null')"
  echo "  uploaded files    $("${DC[@]}" exec -T minio sh -c 'find /bitnami/minio/data -name xl.meta -not -path "*/.minio.sys/*" | wc -l')"
  echo
  if [ "$fail" = 0 ]; then echo "DRILL PASSED, backup $run."; else echo "DRILL FAILED"; fi
  echo "This server now holds real members' data: delete the whole server when you are done."
  exit "$fail"
fi

# The new server keeps writing to the same store with the same password when backups are turned on again.
mkdir -p /etc/agora; chmod 700 /etc/agora
[ -s /etc/agora/restic.pass ] || (umask 077; printf '%s\n' "$RESTIC_PASSWORD" >/etc/agora/restic.pass)
say "install and start (install.sh; keeps the restored settings)"
AGORA_SKIP_BACKUP_SETUP=1 "$HERE/install.sh" "$domain" || die "The data is back but Agora did not start (above). Usual cause: the code here is older than the
backup's. Put the version named under 'settings' (or a newer one) here, then run: sudo $HERE/dc build migrate web && sudo AGORA_SKIP_BACKUP_SETUP=1 $HERE/install.sh $domain"
chown -R "$owner" "$INFRA/.env" "$INFRA/env" "$HERE"
"${DC[@]}" exec -T mastodon-web bin/tootctl feeds build >/dev/null 2>&1 || echo "note: home feeds were not rebuilt; they fill up as people post"
say "done"
echo "Restored backup $run. What was written after it is lost; accounts deleted after it are back: delete them again."
echo "Point the DNS or the tunnel at this server, sign in, look at a chat and a photo. Then turn backups on again:"
echo "  sudo $HERE/backup.sh setup"
