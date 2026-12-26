#!/usr/bin/env bash
# Put a few merged security fixes on a running Agora server without shipping anything else.
# On the server, as root:   bash hotfix.sh          (undo: bash hotfix.sh undo)
# Only the files listed below change, in a new image made from the one that is running. It stops before touching
# anything when the server does not run exactly BASE in those files. The databases are saved first; no migration.
# Nothing secret is printed or sent.
set -euo pipefail
SOURCE="${AGORA_HOTFIX_SOURCE:-https://raw.githubusercontent.com/P1rate5ec/agora}"
BASE=b6681e00415636e002c7ea6d6cf0ff26da2aef72   # what the server runs
FIX=c59beb09f236d58c5d862b28234a2315e2d8cc9c    # where the fixed files come from
TAG=hotfix-1
FILES=(modules/escrow/psbt.py modules/requests/group_interviews.py modules/requests/handlers.py modules/requests/service.py)

stop() { echo "STOPPED: $*" >&2; exit 1; }
command -v docker >/dev/null || stop "docker is not on this machine: is this the Agora server?"
api="$(docker ps -q --filter label=com.docker.compose.project=agora --filter label=com.docker.compose.service=api | head -1)"
[ -n "$api" ] || stop "Agora's API is not running here (or run this with sudo)"
infra="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$api")"
small="$infra/deploy/small-server"
[ -x "$small/dc" ] || stop "no small-server install in $infra"
env="$infra/.env"
running="$(docker inspect -f '{{.Config.Image}}' "$api")"

set_tag() {  # the image tag Agora's own containers use, kept in infra/.env so a later install.sh keeps it too
  cp -p "$env" "$env.new"
  { grep -v '^AGORA_IMAGE_TAG=' "$env" || true; echo "AGORA_IMAGE_TAG=$1"; } >"$env.new"
  mv "$env.new" "$env"
}
healthy() {  # healthy <seconds>: the API and the worker are up on the new image
  local until=$(($(date +%s) + $1)) state
  while :; do
    state="$("$small/dc" ps -a --format '{{.Service}} {{.State}} {{.Health}}' | awk '$1 == "api" || $1 == "worker"')"
    # both must be there, running, and healthy where a health check exists
    if awk '$2 == "running" && ($3 == "" || $3 == "healthy") {n++} END {exit n != 2}' <<<"$state"; then return 0; fi
    [ "$(date +%s)" -ge "$until" ] && { echo "$state"; return 1; }
    sleep 5
  done
}
restart() { "$small/dc" up -d --no-deps api worker; healthy 240; }

if [ "${1:-}" = undo ]; then
  [ -f "$infra/.hotfix-previous-tag" ] || stop "no hotfix to undo"
  set_tag "$(cat "$infra/.hotfix-previous-tag")"
  restart || stop "Agora is not healthy yet: look at $small/dc logs api"
  rm -f "$infra/.hotfix-previous-tag"
  echo "UNDONE: Agora runs the version from before the hotfix."
  exit 0
fi
[ "$running" != "agora/api:$TAG" ] || { echo "ALREADY DONE: this server runs $TAG."; exit 0; }

echo "1/5 checking the version"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
root="$(docker exec -w / "$api" python -c 'import agora, os; print(os.path.dirname(agora.__file__))')"
for f in "${FILES[@]}"; do
  mkdir -p "$work/base/$(dirname "$f")" "$work/fix/$(dirname "$f")"
  curl -fsS --retry 3 "$SOURCE/$BASE/services/agora/$f" -o "$work/base/$f"
  curl -fsS --retry 3 "$SOURCE/$FIX/services/agora/$f" -o "$work/fix/$f"
  docker exec "$api" cat "$root/$f" | cmp -s - "$work/base/$f" || stop "$f on this server is not the expected version; nothing was changed"
done

echo "2/5 saving the databases"
save="${AGORA_BACKUP_DIR:-/var/backups/agora}/$(date +%Y%m%d-%H%M%S)"
umask 077; mkdir -p "$save"
for db in agora-db zulip-db mastodon-db; do
  # shellcheck disable=SC2016  # expanded inside the container
  "$small/dc" exec -T "$db" sh -c 'pg_dumpall -U "${POSTGRES_USER:-postgres}"' </dev/null | gzip >"$save/$db.sql.gz" \
    || stop "could not save $db; nothing was changed"
  [ "$(gunzip -c "$save/$db.sql.gz" | head -c 2000 | wc -c)" -ge 1000 ] || stop "the copy of $db is empty; nothing was changed"
done
cp -p "$env" "$save/settings.env"
echo "    saved in $save (readable by root only)"

echo "3/5 making the fixed image"
printf 'FROM %s\nUSER root\nCOPY fix/ %s/\nUSER agora\n' "$running" "$root" >"$work/Dockerfile"
chmod -R u=rwX,go=rX "$work"
docker build -q -t "agora/api:$TAG" "$work" >/dev/null
docker run --rm --network none --entrypoint python "agora/api:$TAG" -c \
  'import agora.modules.bridge.http, agora.modules.escrow.psbt, agora.modules.requests.router, agora.modules.requests.handlers' \
  || stop "the fixed image does not load; nothing was changed"
old="${running##*:}"
docker tag "agora/web:$old" "agora/web:$TAG"   # the website is unchanged; both images share one tag setting

echo "4/5 restarting the API and the worker"
echo "$old" >"$infra/.hotfix-previous-tag"
set_tag "$TAG"
if ! restart; then
  echo "not healthy: going back to the version from before"
  set_tag "$old"; restart || true; rm -f "$infra/.hotfix-previous-tag"
  stop "the hotfix was taken back; Agora runs the old version"
fi

echo "5/5 checking the site"
new="$("$small/dc" ps -q api)"
for f in "${FILES[@]}"; do docker exec "$new" cat "$root/$f" | cmp -s - "$work/fix/$f" || stop "$f was not replaced"; done
"$small/health.sh" || stop "the fixes are in, but a health check above failed"
echo "DONE: the fixes are live."
