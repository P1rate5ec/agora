#!/usr/bin/env bash
# A whole pretend server (Ubuntu 24.04 with systemd and its own Docker, in one privileged container with a disk of its own)
# on which the real scripts of this folder run with real containers: install the old version, update to this one, updates
# that lose data, fail, are killed or cut off by a restart, a full disk, a dead tunnel, backup, wipe, practice restore,
# restore. The chat and feed engines are small stand-ins (drill/engine); everything else is the real thing.
#   infra/deploy/small-server/test/server-drill.sh [step...]    default: all steps, about an hour; Linux with Docker,
#                                                               12 GB of disk and 4 GB of memory free
#   DRILL_KEEP=1 DRILL_NAME=<name> .../server-drill.sh real-engines    afterwards, on a server kept from a run before: this version
#       from nothing with the REAL chat and feed engines, a feature, a backup, a wipe, a restore; 10 GB more of disk
# Settings: DRILL_OLD (default origin/main) and DRILL_NEW (default HEAD): git revisions; DRILL_NAME; DRILL_KEEP=1 leaves the
# server (docker rm -f <name>; docker volume rm <name>-disk); DRILL_CA=<file> an extra certificate authority to trust;
# DRILL_PREPARE=<script> is run with the server's name once it is up (for example to give its Docker a proxy).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; root="$(cd "$here/../../../.." && pwd)"
[ "$(uname -s)" = Linux ] || { echo "SKIP  needs Linux"; exit 0; }
N="${DRILL_NAME:-agora-server-drill}"; old="${DRILL_OLD:-origin/main}"; new="${DRILL_NEW:-HEAD}"
work="$(mktemp -d)"; failed=(); results=()
cleanup() { rm -rf "$work"; [ -n "${DRILL_KEEP:-}" ] || { docker rm -f "$N"; docker volume rm "$N-disk"; } >/dev/null 2>&1 || true; }
trap cleanup EXIT
in_server() { docker exec "$N" "$@"; }

start_server() {
  mkdir "$work/image"; cp "$here/drill/Dockerfile" "$work/image/"; : >"$work/image/ca.crt"; [ -z "${DRILL_CA:-}" ] || cp "$DRILL_CA" "$work/image/ca.crt"
  docker build -q -t agora-server-drill "$work/image" >/dev/null
  docker rm -f "$N" >/dev/null 2>&1 || true; docker volume rm "$N-disk" >/dev/null 2>&1 || true
  # shellcheck disable=SC2086
  docker run -d --name "$N" --hostname "$N" --privileged --cgroupns=private --memory 8g --tmpfs /run --tmpfs /run/lock \
    -v "$N-disk:/disk" ${DRILL_RUN_ARGS:-} agora-server-drill >/dev/null
  # Its disk is one 40 GB file that only takes what is really used, so it can be filled up without filling this machine's.
  in_server bash -c 'for i in $(seq 30); do systemctl is-system-running 2>/dev/null | grep -qE "running|degraded" && break; sleep 1; done
    systemctl stop docker docker.socket containerd; truncate -s 40G /disk/img; mkfs.ext4 -q -m 1 /disk/img; mkdir -p /data /opt
    echo "/disk/img /data ext4 loop,discard 0 0" >>/etc/fstab; mount /data || exit 1
    for d in var/lib/docker var/lib/containerd var/lib/agora-rollback var/lib/agora-backup var/backups etc/agora opt srv; do
      mkdir -p "/data/$d" "/$d"; echo "/data/$d /$d none bind,x-systemd.requires-mounts-for=/data 0 0" >>/etc/fstab; mount "/$d"; done
    systemctl daemon-reload'
  [ -z "${DRILL_PREPARE:-}" ] || "$DRILL_PREPARE" "$N"
  in_server systemctl start docker
}
next_version() {  # what "update" brings: DRILL_NEW as it is now, on a server kept from a run before
  rm -rf "$work/trees"; tree new "$new"; in_server rm -rf /srv/trees/new; tar -C "$work" -cf - trees | docker exec -i "$N" tar -C /srv -xf -
}
tree() {  # tree <name> <revision>: the code of that revision, with the stand-ins for the engines
  local t="$work/trees/$1"; mkdir -p "$t"
  git -C "$root" archive "$2" infra scripts docs services web .gitignore | tar -x -C "$t"
  if [ ! -d "$t/infra/deploy/small-server" ]; then  # older than the small server: its own settings, today's scripts
    mkdir "$work/own"; cp -R "$t/infra/env" "$t/infra/.env.example" "$work/own/"; rm -rf "$t/infra"
    git -C "$root" archive "$new" infra | tar -x -C "$t"; cp "$work/own/.env.example" "$t/infra/"; cp "$work"/own/env/*.example "$t/infra/env/"
  fi
  rm -rf "$t/services/tests"; python3 "$here/drill/patch-tree.py" "$t" ${DRILL_CA:+ca} ${DRILL_ENGINES:-}
}
build() {
  tree old "$old"; tree new "$new"
  tar -C "$work" -cf - trees | docker exec -i "$N" tar -C /srv -xf -; scripts
  # With an extra certificate authority the builds inside need it too: base images that trust it, under the names patch-tree.py gave.
  [ -z "${DRILL_CA:-}" ] || in_server bash -c 'set -e; mkdir -p /tmp/base; cp /usr/local/share/ca-certificates/drill-ca.crt /tmp/base/ca.crt; cd /tmp/base
    for k in python node; do from="$(sed -n "s/^# drill: $k from //p" /srv/trees/new/services/Dockerfile /srv/trees/new/web/Dockerfile)"
      printf "FROM %s\nCOPY ca.crt /drill-ca.crt\nENV PIP_CERT=/drill-ca.crt SSL_CERT_FILE=/drill-ca.crt NODE_EXTRA_CA_CERTS=/drill-ca.crt\n" "$from" >Dockerfile
      docker build -q -t "agora-test/$k:1" .; done'
  in_server bash -c 'set -e; for v in old new; do cd /srv/trees/$v
    docker build -q --build-context infra=infra -t agora/api:$v services; docker build -q -t agora/web:$v web; done
    docker tag agora/api:old agora/api:small; docker build -q -t agora-test/engine:1 /srv/drill/engine'
}
scripts() { tar -C "$here" -cf - drill | docker exec -i "$N" tar -C /srv -xf -; }
step() {
  local s=$SECONDS; echo; echo "== $*"
  if docker exec -e UPDATE_SKIP_BUILD="${UPDATE_SKIP_BUILD:-}" "$N" bash /srv/drill/steps.sh "$@"; then results+=("ok    $* ($((SECONDS - s)) s)"); else results+=("FAIL  $* ($((SECONDS - s)) s)"); failed+=("$*"); fi
}
restart() { echo; echo "== restart of the server"; docker restart -t 60 "$N" >/dev/null; }

run() {
  case "$1" in
    server) start_server ;; build) build ;;
    cut-by-kill) step cut good; step killed ;;
    cut-by-restart) step cut good; restart; step restarted ;;
    reboot) step snapshot; restart; step reboot-check ;;
    loses-members|bad-migration) step broken "$1" ;;
    next-version) next_version ;;
    real-engines) DRILL_ENGINES=real; next_version; DRILL_ENGINES=""; in_server bash /srv/drill/version.sh new; for t in wipe install seed memory feature backup; do step "$t"; done
      run practice-restore; step restore; step memory ;;
    fresh-install) step wipe; step install ;;   # this version from nothing
    practice-restore) step wipe; step restore --drill; step wipe ;;
    *) step "$1" ;;
  esac
}
docker inspect "$N" >/dev/null 2>&1 && scripts   # a server from an earlier run (DRILL_KEEP): today's steps
steps=("$@"); [ $# -gt 0 ] || steps=(server build prepare install seed update watch feature mcp loses-members bad-migration cut-by-kill cut-by-restart
  reboot tunnel full-disk-update full-disk backup practice-restore restore memory smoke fresh-install)
for s in "${steps[@]}"; do run "$s"; done
echo; printf '%s\n' ${results[@]+"${results[@]}"}
if [ "${#failed[@]}" = 0 ]; then echo "SERVER DRILL PASSED"; else echo "SERVER DRILL FAILED: ${failed[*]}"; exit 1; fi
