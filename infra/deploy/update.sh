#!/usr/bin/env bash
# Update Agora's own parts (API, worker, website, database schema) on a running small server to one exact commit.
# On the server, as root:   bash update.sh <40-character commit>        (back again: bash update.sh undo yes)
# The chat engine, feed engine, sign-in service and their settings are not touched. Images are built here first, while
# the site keeps running; then the API stops for about a minute for the database changes. All databases are saved
# before that, and anything that goes wrong puts the old version and its database back. Nothing secret is printed.
#   AGORA_BUILD_ARGS="--build-arg K=V ..." is passed to docker build (a server behind a proxy).
set -euo pipefail
SOURCE="${AGORA_UPDATE_SOURCE:-https://codeload.github.com/P1rate5ec/agora/tar.gz}"

stop() { echo "STOPPED: $*" >&2; exit 1; }
command -v docker >/dev/null || stop "docker is not on this machine: is this the Agora server?"
api="$(docker ps -aq --filter label=com.docker.compose.project=agora --filter label=com.docker.compose.service=api | head -1)"
[ -n "$api" ] || stop "Agora's API is not on this machine (or run this with sudo)"
infra="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$api")"
small="$infra/deploy/small-server"
[ -x "$small/dc" ] || stop "no small-server install in $infra"
env="$infra/.env"
state="$infra/.update-previous"   # "<old tag> <folder with its copies>", for undo
running="$(docker inspect -f '{{.Config.Image}}' "$api")"; old="${running##*:}"
exec 9>"$infra/.update-lock"; flock -n 9 || stop "another update is running"

get() { sed -n "s/^$1=//p" "$2" 2>/dev/null | tail -1; }
set_kv() {  # set_kv <file> <name> <value>: keeps the file's owner and mode
  local new; new="$(mktemp)"
  { grep -v "^$2=" "$1" || true; echo "$2=$3"; } >"$new"
  cat "$new" >"$1"; rm -f "$new"
}
healthy() {  # healthy <seconds>: API, worker and website are up
  local until=$(($(date +%s) + $1)) now
  while :; do
    now="$("$small/dc" ps -a --format '{{.Service}} {{.State}} {{.Health}}' | awk '$1 == "api" || $1 == "worker" || $1 == "web"')"
    if awk '$2 == "running" && ($3 == "" || $3 == "healthy") {n++} END {exit n != 3}' <<<"$now"; then return 0; fi
    [ "$(date +%s)" -ge "$until" ] && { echo "$now"; return 1; }
    sleep 5
  done
}
start() { "$small/dc" up -d --no-deps api worker web </dev/null && healthy 300; }
db_shell() { "$small/dc" exec -T agora-db sh -euc "$1"; }
restore_db() {  # put Agora's own database back exactly as it was in <file>
  # shellcheck disable=SC2016  # expanded inside the container
  db_shell 'psql -qU "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 \
      -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE)" -c "CREATE DATABASE \"$POSTGRES_DB\""' </dev/null >/dev/null
  # shellcheck disable=SC2016
  db_shell 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error' <"$1"
}
go_back() {  # go_back <tag> <folder>
  "$small/dc" stop api worker </dev/null >/dev/null 2>&1 || true
  restore_db "$2/agora-before.dump" || stop "could not put the database back; the copy is $2/agora-before.dump. Agora is stopped"
  set_kv "$env" AGORA_IMAGE_TAG "$1"
  start || stop "the old version is back but not healthy yet: look at $small/dc logs api"
}

if [ "${1:-}" = undo ]; then
  [ -f "$state" ] || stop "no update to undo"
  read -r old save <"$state"
  [ "${2:-}" = yes ] || stop "undo also takes back everything members did since the update. To go on: bash update.sh undo yes"
  go_back "$old" "$save"; rm -f "$state"
  echo "UNDONE: Agora runs the version and the database from before the update."
  exit 0
fi
commit="${1:-}"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || stop "usage: bash update.sh <40-character commit>"
tag="main-${commit:0:12}"
[ "$old" != "$tag" ] || { echo "ALREADY DONE: this server runs $tag."; exit 0; }

work="$(mktemp -d)"; swap=""
cleanup() { rm -rf "$work"; if [ -n "$swap" ]; then swapoff "$swap" 2>/dev/null || true; rm -f "$swap"; fi; }
trap cleanup EXIT

echo "1/6 checking this server"
free_kb="$(df -Pk "$(docker info -f '{{.DockerRootDir}}')" | awk 'NR == 2 {print $4}')"
[ "$free_kb" -ge 10000000 ] || stop "less than 10 GB free on the disk; nothing was changed"
curl -fsSL --retry 3 "$SOURCE/$commit" | tar xz -C "$work" --strip-components=1 || stop "could not download the new version; nothing was changed"
known="$(docker run --rm --network none --entrypoint sh "$running" -c 'ls migrations/versions/*.py | xargs -n1 basename')"
for f in $known; do
  [ -f "$work/services/migrations/versions/$f" ] || stop "this server is not an older version of $commit ($f is unknown there); nothing was changed"
done

echo "2/6 building the new version (10 to 25 minutes; Agora keeps running)"
mem_kb="$(awk '/^(MemAvailable|SwapFree):/ {s += $2} END {print s}' /proc/meminfo)"
if [ "$mem_kb" -lt 5000000 ]; then   # the website build needs memory the running engines may not leave
  swap="$(mktemp /var/tmp/agora-swap.XXXXXX)"; chmod 600 "$swap"
  if ! { dd if=/dev/zero of="$swap" bs=1M count=4096 status=none && mkswap "$swap" >/dev/null && swapon "$swap"; } 2>/dev/null; then
    rm -f "$swap"; swap=""; stop "not enough free memory to build; nothing was changed"
  fi
fi
# infra/ is a named build context in services/Dockerfile; copied in here so that a Docker without buildx works too.
mkdir "$work/services/_infra"; cp -R "$work/infra/workspace-templates" "$work/infra/workspace-installs" "$work/services/_infra/"
sed -i 's#^COPY --from=infra /#COPY _infra/#' "$work/services/Dockerfile"
read -ra extra <<<"${AGORA_BUILD_ARGS:-}"
for part in services:api web:web; do
  docker build -q ${extra[@]+"${extra[@]}"} -t "agora/${part#*:}:$tag" "$work/${part%:*}" >/dev/null \
    || stop "the ${part#*:} image could not be built; nothing was changed"
done
if [ -n "$swap" ]; then swapoff "$swap" && rm -f "$swap" && swap=""; fi

echo "3/6 saving the databases"
save="${AGORA_BACKUP_DIR:-/var/backups/agora}/$(date +%Y%m%d-%H%M%S)"
umask 077; mkdir -p "$save"
for db in agora-db zulip-db mastodon-db; do
  # shellcheck disable=SC2016  # expanded inside the container
  "$small/dc" exec -T "$db" sh -c 'pg_dumpall -U "${POSTGRES_USER:-postgres}"' </dev/null | gzip >"$save/$db.sql.gz" \
    || stop "could not save $db; nothing was changed"
  [ "$(gunzip -c "$save/$db.sql.gz" | head -c 2000 | wc -c)" -ge 1000 ] || stop "the copy of $db is empty; nothing was changed"
done
cp -p "$env" "$save/settings.env"; cp -Rp "$infra/env" "$save/env"
echo "    saved in $save (readable by root only)"

echo "4/6 adding the one new setting"
# The key for payloads sealed on the server. The API and the worker must have the same one, and it never changes.
seal="$(get AGORA_SEAL_SERVER_KEY "$env")"
[ -n "$seal" ] || seal="$(get AGORA_SEAL_SERVER_KEY "$infra/env/api-transitional.env")"
[ -n "$seal" ] || seal="$(openssl rand -base64 32)"
for f in "$env" "$infra/env/api-transitional.env" "$infra/env/worker-transitional.env"; do
  [ -f "$f" ] || touch "$f"
  set_kv "$f" AGORA_SEAL_SERVER_KEY "$seal"
done

echo "5/6 changing the database and starting the new version (Agora is away for about a minute)"
"$small/dc" stop api worker </dev/null
# shellcheck disable=SC2016  # expanded inside the container
if ! db_shell 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' </dev/null >"$save/agora-before.dump" || [ ! -s "$save/agora-before.dump" ]; then
  start || true; stop "could not save Agora's database a last time; the old version is running again"
fi
set_kv "$env" AGORA_IMAGE_TAG "$tag"
if ! "$small/dc" run --rm --no-deps -T migrate </dev/null >"$save/migrate.log" 2>&1 || ! start; then
  echo "not healthy: going back to the version from before"
  "$small/dc" logs --tail 200 api worker web >"$save/failed.log" 2>&1 || true
  go_back "$old" "$save"
  stop "the update was taken back; Agora runs the old version. Details: $save/migrate.log and failed.log"
fi
echo "$old $save" >"$state"
rm -f "$infra/.hotfix-previous-tag"   # the hotfix is part of the new version; its undo would no longer fit

echo "6/6 checking the site"
"$small/health.sh" || stop "the new version is live, but a health check above failed"
echo "DONE: Agora runs $commit."
