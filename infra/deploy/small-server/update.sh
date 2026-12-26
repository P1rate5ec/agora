#!/usr/bin/env bash
# Put a new version of Agora on the small server: back up, get the code, build, stop, copy the data aside, start (which
# migrates the databases), check. If any step fails it goes back by itself to the version and the data from before.
#   sudo infra/deploy/small-server/update.sh                    a clone: the newest version of the branch it is on
#   sudo infra/deploy/small-server/update.sh --from <folder or zip>   the new server package
#   sudo infra/deploy/small-server/update.sh --rollback         go back after an update that looked fine (within a week);
#                                                               what members wrote since the update is lost
#   sudo infra/deploy/small-server/update.sh --recover          only finishes going back when an update was cut off (a reboot,
#                                                               a killed process); a timer calls it while an update runs
# Options: --no-backup (go on although the off-server backup is not set up or fails), --force (although Agora is unhealthy now).
# Members cannot reach Agora from the stop until the end: 3 to 10 minutes. What somebody writes in the last of those
# minutes, after the new version is up but before the check fails, is lost if it goes back.
set -euo pipefail
HERE="$(cd "${AGORA_SMALL_DIR:-$(dirname "$0")}" && pwd)"; INFRA="$(cd "$HERE/../.." && pwd)"; REPO="$(cd "$INFRA/.." && pwd)"
BASE="${AGORA_ROLLBACK_DIR:-/var/lib/agora-rollback}"; ROLL="$BASE/last"
WORK="$BASE/work"   # the checks before an update write here: the copy of the last update stays until they pass
HLOG="$ROLL/health.log"
# What belongs to this server, not to a version of the code.
KEEP=(infra/.env infra/env infra/deploy/small-server/accounts.txt infra/deploy/small-server/.images-loaded infra/deploy/small-server/Caddyfile.small)
IMAGES="agora/api agora/web"
# Not copied: photos (a new version only adds files; the backup has them) and the short-lived record keys, which must
# not outlive their deletion (docs/security/KEYS_AND_ERASURE.md).
SKIP_VOLUMES=" agora_minio-data agora_agora-keys "
die() { echo "$*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }
# Written beside and moved into place: on a full disk or a power cut the old step stays, never an empty file, which would
# read as "no copy here" and let the next update delete the only way back.
step() { echo "$1" >"$ROLL/.step" && [ -s "$ROLL/.step" ] && mv -f "$ROLL/.step" "$ROLL/step"; }
unfinished() { [ -s "$ROLL/step" ] && case "$(cat "$ROLL/step")" in done|went-back|prepared) return 1 ;; esac; }
get() { sed -n "s/^$1=//p" "$INFRA/.env" | tail -1; }
# Whose files these are, asked before any of them is replaced.
OWNER="$(stat -c %u:%g "$INFRA/docker-compose.yml")"
# git works as the owner of the clone, so that its files stay theirs.
g() {
  local u; u="$(stat -c %U "$REPO/.git")"
  if [ "$u" = root ]; then git -C "$REPO" "$@"
  else runuser -u "$u" -- env HOME="$(getent passwd "$u" | cut -d: -f6)" git -C "$REPO" "$@"; fi
}
mount_of() { docker volume inspect -f '{{.Mountpoint}}' "$1"; }
volumes() {
  docker volume ls -q --filter label=com.docker.compose.project=agora | while read -r v; do
    case "$SKIP_VOLUMES" in *" $v "*) ;; *) echo "$v" ;; esac
  done
}

healthy() {  # healthy <minutes>: every service answers within that time
  local until=$(($(date +%s) + $1 * 60))
  while :; do
    "$HERE/health.sh" --services >"$HLOG" 2>&1 && return 0
    [ "$(date +%s)" -lt "$until" ] || { grep FAIL "$HLOG" || true; return 1; }
    sleep 10
  done
}

put_code() {  # put_code <tar of a whole tree>: make the code equal to it, except what belongs to this server
  local new="$ROLL/new.list" old="$ROLL/old.list" ex=() k f
  for k in "${KEEP[@]}"; do ex+=(--exclude="./$k"); done
  (cd "$REPO" && find . -path ./.git -prune -o \( -type f -o -type l \) -print | sort) >"$old"
  tar -tf "$1" | grep -v '/$' | sort >"$new"
  grep -qx ./infra/docker-compose.yml "$new" || { echo "$1 does not hold Agora's code" >&2; return 1; }
  tar -C "$REPO" "${ex[@]}" --no-same-owner -xpf "$1" || return 1
  # Files the other version does not have would mislead it (a migration, for example).
  comm -23 "$old" "$new" | while IFS= read -r f; do
    for k in "${KEEP[@]}" infra/deploy/small-server/agora-images.tar.gz infra/deploy/small-server/backup-manifest.txt infra/branding/dist-chat; do
      case "$f" in "./$k"|"./$k/"*) continue 2 ;; esac
    done
    rm -f "${REPO:?}/${f:?}"
  done
  chown -R "$OWNER" "$REPO"
}
code_back() {
  if [ -s "$ROLL/head" ]; then g reset -q --keep "$(cat "$ROLL/head")"
  elif [ -s "$ROLL/code.tar" ]; then put_code "$ROLL/code.tar"; fi
}
settings_back() {
  local k
  for k in "${KEEP[@]}"; do
    [ -e "$ROLL/settings/$k" ] || continue
    if [ -d "$ROLL/settings/$k" ]; then cp -a "$ROLL/settings/$k/." "$REPO/$k/"; else cp -a "$ROLL/settings/$k" "$REPO/$k"; fi || return 1
  done
}
data_back() {
  local copy v m
  for copy in "$ROLL"/volumes/*; do
    [ -d "$copy" ] || continue
    v="$(basename "$copy")"; m="$(mount_of "$v")"
    find "${m:?}" -mindepth 1 -delete && cp -a --reflink=auto "$copy/." "$m/" \
      || { echo "COULD NOT PUT THE DATA OF $v BACK; the copy is in $copy"; return 1; }
  done
}

# An update can be cut off where nothing here can react: a reboot, a power cut, a killed process. While one runs, a timer
# (also right after a boot) calls --recover from a copy of this file; it waits for the lock and then goes back.
recover_timer() {  # recover_timer on|off
  local units="${AGORA_SYSTEM_ROOT:-}/etc/systemd/system"
  command -v systemctl >/dev/null && [ -d "${AGORA_SYSTEM_ROOT:-}/run/systemd/system" ] || return 0
  if [ "$1" = off ]; then systemctl disable --now agora-update-recover.timer >/dev/null 2>&1 || true; return 0; fi
  # Not started by the timer itself, which stops with it: a copy, because the code under $HERE is being replaced.
  cp "$HERE/update.sh" "$BASE/recover.sh" && chmod 700 "$BASE/recover.sh" && mkdir -p "$units" || return 1
  printf '[Unit]\nDescription=Agora: go back when an update was cut off\nAfter=docker.service\nWants=docker.service\n\n[Service]\nType=oneshot\nTimeoutStartSec=infinity\nEnvironment="AGORA_SMALL_DIR=%s" "AGORA_ROLLBACK_DIR=%s"\nExecStart=/bin/bash "%s/recover.sh" --recover\n' \
    "$HERE" "$BASE" "$BASE" >"$units/agora-update-recover.service"
  printf '[Unit]\nDescription=Schedule: agora-update-recover, only on while an update runs\n\n[Timer]\nOnActiveSec=5min\nOnBootSec=1min\nOnUnitInactiveSec=5min\n\n[Install]\nWantedBy=timers.target\n' \
    >"$units/agora-update-recover.timer"
  systemctl daemon-reload && systemctl enable --now agora-update-recover.timer >/dev/null 2>&1
}

go_back() {
  local at i
  trap '' INT TERM HUP; set +e
  at="$(sed 's/^going-back-from-//' "$ROLL/step")"   # "going back" itself may have been interrupted: do the same again
  say "going back to the version from before"
  # A full disk may be why this is happening: give the way back its room first. The copy of the data is only needed when
  # the new version has run on the data.
  rm -f "$ROLL/ballast" "$ROLL/new.tar"
  case "$at" in new-code|stopped) rm -rf "${ROLL:?}/volumes"/* ;; esac
  step "going-back-from-$at"
  case "$at" in started|stopped|done) "$HERE/dc" down --remove-orphans --timeout 60 >/dev/null 2>&1 ;; esac
  code_back || { echo "COULD NOT PUT THE OLD CODE BACK in $REPO"; return 1; }
  settings_back || { echo "COULD NOT PUT THE OLD SETTINGS BACK; they are in $ROLL/settings"; return 1; }
  bash "$INFRA/branding/scripts/build-edge.sh" >/dev/null 2>&1
  for i in $IMAGES; do
    if docker image inspect "$i:before-update" >/dev/null 2>&1; then docker tag "$i:before-update" "$i:small"; fi
  done
  case "$at" in started|done) data_back || return 1 ;; esac
  case "$at" in started|stopped|done)
    "$HERE/dc" up -d --remove-orphans >"$ROLL/up.log" 2>&1 || "$HERE/dc" up -d --remove-orphans >>"$ROLL/up.log" 2>&1
    healthy 15 || { echo "THE OLD VERSION AND DATA ARE BACK BUT NOT HEALTHY: look at $HERE/health.sh"; step went-back; return 1; } ;;
  esac
  step went-back
  recover_timer off
  echo "The version from before is running with the data from before the update."
}
failed() {
  echo; echo "THE UPDATE FAILED at step '$(cat "$ROLL/step")'."
  go_back || die "GOING BACK DID NOT FINISH. See above; logs are in $ROLL. To try again: sudo $HERE/update.sh --rollback"
  die "NOT UPDATED. Nothing was lost except what was written during the last minutes of the attempt."
}

put_in() {  # everything that changes something; uses new_code from main
  local f v
  if [ -n "$new_code" ]; then
    tar -C "$new_code" --exclude=./.git -cf "$ROLL/new.tar" .
    put_code "$ROLL/new.tar"; rm -f "$ROLL/new.tar"
  else
    g pull -q --ff-only
    echo "from $(cut -c1-10 "$ROLL/head") to $(g rev-parse HEAD | cut -c1-10)"
  fi
  # Before the build: the website carries it, so that an error report says which version it came from.
  if [ -n "$new_code" ]; then v="package-$(date -u +%Y%m%d%H%M)"; else v="$(g rev-parse --short=12 HEAD)"; fi
  f="$(mktemp "$INFRA/.env.XXXXXX")"   # moved into place whole, like install.sh does
  { grep -v '^AGORA_RELEASE_SHA=' "$INFRA/.env"; echo "AGORA_RELEASE_SHA=$v"; } >"$f"
  chmod --reference="$INFRA/.env" "$f"; chown --reference="$INFRA/.env" "$f"; mv -f "$f" "$INFRA/.env"
  f="$HERE/agora-images.tar.gz"
  if [ -n "$new_code" ] && [ -f "$f" ] && [ "$(cksum <"$f")" != "$(cat "$HERE/.images-loaded" 2>/dev/null)" ]; then
    gunzip -c "$f" | docker load >/dev/null; cksum <"$f" >"$HERE/.images-loaded"
  elif [ -z "${UPDATE_SKIP_BUILD:-}" ]; then
    echo "building Agora's images (20 to 30 minutes on 2 CPUs)"
    "$HERE/dc" build migrate web >"$ROLL/build.log" 2>&1 || { tail -20 "$ROLL/build.log"; false; }
    # Every build leaves layers behind; keep enough for the next one to be quick, not a full disk after some months.
    { docker builder prune -f --keep-storage 4GB || docker builder prune -f --reserved-space 4GB; } >/dev/null 2>&1 || true   # older / newer Docker
  fi
  "$HERE/dc" pull --quiet --ignore-buildable >/dev/null 2>&1 || echo "note: some engine images could not be fetched now; the start fails if one is missing"

  say "stopping Agora and copying its data aside"
  step stopped
  "$HERE/dc" stop --timeout 60 >/dev/null 2>&1
  for v in $(volumes); do cp -a --reflink=auto "$(mount_of "$v")" "$ROLL/volumes/$v"; done
  sync -f "$ROLL"   # on the disk before the new version may touch the data: a power cut must not cost both
  echo "$(du -sh "$ROLL/volumes" | cut -f1) copied"

  say "starting the new version (install.sh)"
  step started
  AGORA_SKIP_BACKUP_SETUP=1 "$HERE/install.sh" "$(get DOMAIN)" >"$ROLL/install.log" 2>&1 || { tail -25 "$ROLL/install.log"; false; }
  chown -R "$OWNER" "$INFRA/.env" "$INFRA/env" "$HERE"
  say "check"
  healthy 10
}

main() {
  local from="" backup=1 force=0 back=0 answer="" new_code="" need_kb free_kb v k i
  while [ $# -gt 0 ]; do
    case "$1" in
      --from) from="${2:?--from needs a folder or a zip}"; shift ;;
      --rollback) back=1 ;; --recover) back=2 ;; --no-backup) backup=0 ;; --force) force=1 ;;
      *) sed -n '2,14p' "$0" | cut -c3-; exit 2 ;;
    esac; shift
  done
  [ "$(id -u)" = 0 ] || die "run it with sudo"
  mkdir -p "$BASE"; chmod 700 "$BASE"
  exec 8>"$BASE/lock"; flock -n 8 || { [ "$back" = 2 ] && exit 0; die "another update is running"; }

  if [ "$back" = 2 ]; then
    # Nobody holds the lock, so an unfinished step means its update is dead.
    if unfinished; then go_back; exit $?; fi
    recover_timer off; exit 0
  fi
  if [ "$back" = 1 ]; then
    [ -s "$ROLL/step" ] || die "there is no copy to go back to"
    case "$(cat "$ROLL/step")" in
      went-back|prepared) die "there is nothing to go back from" ;;
      done)
        answer="${UPDATE_CONFIRM:-}"
        [ -n "$answer" ] || read -rp "Everything written since the update ($(date -r "$ROLL/step")) will be lost. Type 'rollback' to go on: " answer
        [ "$answer" = rollback ] || die "nothing was changed" ;;
    esac
    go_back; exit $?
  fi
  if unfinished; then die "An earlier update stopped half way. First run: sudo $HERE/update.sh --rollback"; fi
  # Nothing of the last update's copy is touched until this one is sure to go ahead: it may be the only way back.
  rm -rf "$WORK"; mkdir "$WORK"; HLOG="$WORK/health.log"; trap 'rm -rf "$WORK/unpacked"' EXIT

  say "checks"
  if [ "$force" = 0 ] && ! healthy 1; then die "Agora is not healthy now, so an update could not be judged. Repair it first, or add --force."; fi
  if [ -n "$from" ]; then
    [ -e "$from" ] || die "no such file or folder: $from"
    if [ -f "$from" ]; then
      command -v unzip >/dev/null || die "install unzip first"
      mkdir "$WORK/unpacked"; unzip -q "$from" -d "$WORK/unpacked"; from="$WORK/unpacked"
    fi
    new_code="$(find "$from" -maxdepth 6 -path '*/infra/deploy/small-server/install.sh' | head -1)"
    [ -n "$new_code" ] || die "no Agora server package in $from"
    new_code="$(cd "$(dirname "$new_code")/../../.." && pwd)"
    [ "$new_code" != "$REPO" ] || die "unpack the new package into its own folder, not over the running one"
  else
    [ -e "$REPO/.git" ] || die "this is not a git clone: give the new server package with --from <folder or zip>"
    g diff --quiet HEAD || die "files of the code were changed by hand here (git -C $REPO status); undo or commit that first"
  fi
  need_kb=8000000
  for v in $(volumes); do need_kb=$((need_kb + $(du -sk "$(mount_of "$v")" | cut -f1))); done
  free_kb="$(df -Pk "$BASE" | awk 'NR==2 {print $4}')"
  # The copy of the last update makes room for the new one.
  [ ! -d "$ROLL" ] || free_kb=$((free_kb + $(du -sk "$ROLL" | cut -f1)))
  [ "$free_kb" -gt "$need_kb" ] || die "not enough free disk: $((free_kb / 1048576)) GiB, needs about $((need_kb / 1048576 + 1)) GiB"
  echo "ok"

  say "backup"
  if AGORA_UPDATE_RUNNING=1 "$HERE/backup.sh" run >"$WORK/backup.log" 2>&1; then tail -1 "$WORK/backup.log"
  else
    tail -3 "$WORK/backup.log"
    [ "$backup" = 0 ] || die "no backup, no update (README.md, Backups; --no-backup goes on without one)"
  fi

  say "new code and images (Agora keeps running)"
  rm -rf "$ROLL"; mkdir -p "$ROLL/settings" "$ROLL/volumes"; touch "$ROLL/since"; step prepared
  head -c 200000000 /dev/zero >"$ROLL/ballast"   # room for going back when the disk fills up meanwhile
  cp "$WORK"/*.log "$ROLL/"; HLOG="$ROLL/health.log"
  "$HERE/backup.sh" expire-timer || echo "WARNING: the daily removal of old copies could not be set up (above)"
  for k in "${KEEP[@]}"; do
    [ -e "$REPO/$k" ] || continue
    mkdir -p "$ROLL/settings/$(dirname "$k")"; cp -a "$REPO/$k" "$ROLL/settings/$k"
  done
  for i in $IMAGES; do docker tag "$i:small" "$i:before-update"; done
  # Old images of earlier updates: nothing can go back to them any more. Images in use stay.
  docker image prune -f >/dev/null 2>&1 || true
  if [ -z "$new_code" ]; then g rev-parse HEAD >"$ROLL/head"
  else tar -C "$REPO" --exclude=./.git --exclude='./infra/deploy/small-server/agora-images.tar.gz' -cf "$ROLL/code.tar" .; fi
  recover_timer on || echo "WARNING: if this machine restarts during the update, run: sudo $HERE/update.sh --rollback"
  step new-code
  # In a subshell that stops at the first error. Ctrl-C ends the subshell only, and a lost connection not even that:
  # this process always gets to the check below.
  trap : INT TERM; trap '' HUP
  set +e; ( set -e; put_in ); i=$?; set -e
  [ "$i" = 0 ] || failed
  step "done"
  rm -f "$ROLL/ballast"; recover_timer off
  echo "UPDATED. The version and data from before stay on this server for a week: sudo $HERE/update.sh --rollback"
}
# Everything is read before anything runs: the update replaces this file.
main "$@"; exit
