#!/usr/bin/env bash
# The copy update.sh keeps for going back: a later update attempt leaves it alone until its checks and backup have
# passed, and it is removed after a week with or without backups. Temp folders, stand-ins for docker, health.sh,
# install.sh and backup.sh's surroundings; no Docker, no root. Needs Linux (flock), like the scripts themselves.
# Usage: infra/deploy/small-server/test/rollback-test.sh
set -uo pipefail
src="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v flock >/dev/null || { echo "SKIP  no flock here: these scripts run on a Linux server only"; exit 0; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
fails=0
check() { local d="$1"; shift; if "$@"; then echo "PASS  $d"; else echo "FAIL  $d"; tail -n 8 "$work/out"; fails=$((fails + 1)); fi; }
has() { grep -q -- "$1" "$work/out"; }

mkdir "$work/bin" "$work/vol"
export PATH="$work/bin:$PATH" AGORA_ROLLBACK_DIR="$work/rollback" AGORA_SYSTEM_ROOT="$work/sys" UPDATE_SKIP_BUILD=1
export STUB="$work"
stub() { cat >"$work/bin/$1"; chmod +x "$work/bin/$1"; }
stub id <<'X'
#!/bin/sh
echo 0
X
stub docker <<'X'
#!/bin/sh
case "$1 $2" in
  "volume ls") echo agora_demo ;;
  "volume inspect") echo "$STUB/vol" ;;
esac
exit 0
X
stub df <<'X'
#!/bin/sh
echo "Filesystem 1024-blocks Used Available Capacity Mounted"
echo "x 1 1 $(cat "$STUB/free") 1% /"
X
# A clock that jumps 10 minutes at each look, so that waiting for a healthy service ends at once.
real_date="$(command -v date)"; export real_date
stub date <<'X'
#!/bin/sh
[ "$*" = +%s ] || exec "$real_date" "$@"
n=$(($(cat "$STUB/clock" 2>/dev/null || echo 0) + 600)); echo "$n" >"$STUB/clock"; echo "$n"
X
stub sleep <<'X'
#!/bin/sh
X
stub systemctl <<'X'
#!/bin/sh
echo "$@" >>"$STUB/systemctl.log"
X

repo="$work/repo"; small="$repo/infra/deploy/small-server"
mkdir -p "$small" "$repo/infra/env"; touch "$repo/infra/env/keep"; echo "services: {}" >"$repo/infra/docker-compose.yml"; echo "DOMAIN=agora.test" >"$repo/infra/.env"
cp "$src/update.sh" "$src/backup.sh" "$small/"
printf '#!/bin/sh\nexit 0\n' >"$small/dc"
printf '#!/bin/sh\n[ ! -e "$STUB/unhealthy" ] || { echo "FAIL  API"; exit 1; }\n' >"$small/health.sh"
printf '#!/bin/sh\n[ ! -e "$STUB/install-fails" ]\n' >"$small/install.sh"
chmod +x "$small"/*
cp -a "$repo" "$work/package"
# The real backup.sh stays beside the stand-in, for the tests of "run" below.
cp "$small/backup.sh" "$work/backup.real"
printf '#!/bin/sh\ncase "$1" in\n  run) [ ! -e "$STUB/backup-fails" ] || { echo "BACKUP FAILED"; exit 1; }; echo "backup complete" ;;\n  *) exec bash "$STUB/backup.real" "$@" ;;\nesac\n' >"$small/backup.sh"
cp "$small/backup.sh" "$work/package/infra/deploy/small-server/backup.sh"

last="$work/rollback/last"
old_copy() {  # the copy a finished update left, with 3 MB of data
  rm -rf "$work/vol"/* "$work/rollback" "$work/unhealthy" "$work/backup-fails" "$work/install-fails"; mkdir -p "$last/volumes/agora_demo"
  head -c 3000000 /dev/urandom >"$last/volumes/agora_demo/marker"; echo "done" >"$last/step"; touch "$last/since"
  echo 90000000 >"$work/free"; echo now >"$work/vol/data"
}
update() { bash "$small/update.sh" "$@" >"$work/out" 2>&1; }
kept() { [ -s "$last/volumes/agora_demo/marker" ] && [ "$(cat "$last/step")" = "done" ]; }
replaced() { [ ! -e "$last/volumes/agora_demo/marker" ] && [ -e "$last/volumes/agora_demo/data" ]; }
refused() { ! update "$@"; }

old_copy; touch "$work/unhealthy"
check "unhealthy now: update refuses" refused --from "$work/package"
check "  and says why" has "not healthy now"
check "  and the copy is still there" kept
rm "$work/unhealthy"; UPDATE_CONFIRM=rollback update --rollback
check "  and --rollback still goes back" has "from before is running"

old_copy
check "bad package: update refuses" refused --from "$work/nothing-here"
check "  copy kept" kept
old_copy; echo 1000 >"$work/free"
check "disk too full: update refuses" refused --from "$work/package"
check "  copy kept" kept
old_copy; touch "$work/backup-fails"
check "backup fails: update refuses" refused --from "$work/package"
check "  copy kept" kept

old_copy; echo 7999000 >"$work/free"   # short of 8 GB by 1 MB; the old copy holds 3 MB
check "the old copy counts as free room" update --from "$work/package"
check "  the version is named after its date" grep -qE "^AGORA_RELEASE_SHA=package-20[0-9]{10}$" "$repo/infra/.env"
check "  and is replaced by the new one" replaced
check "  dated, for its removal" test -e "$last/since"
check "  and the daily removal is set up" test -x "$work/sys/usr/local/sbin/agora-rollback-expire"
old_copy; echo 7990000 >"$work/free"
check "  but not more room than it holds" refused --from "$work/package"

old_copy; touch "$work/unhealthy"
check "--force goes on although unhealthy (and going back says so)" refused --from "$work/package" --force
check "  with a new copy, not the old one" test ! -e "$last/volumes/agora_demo/marker"

# ---- an update that was cut off
cut_off() {  # cut_off <step>: what is on disk when the machine stopped at that step
  old_copy; rm -rf "$last"; mkdir -p "$last/settings/infra" "$last/volumes/agora_demo"
  echo before >"$last/volumes/agora_demo/data"; echo half-migrated >"$work/vol/data"
  cp "$repo/infra/.env" "$last/settings/infra/.env"; echo "DOMAIN=half.written" >"$repo/infra/.env"; echo "$1" >"$last/step"; echo x >"$last/ballast"
}
stepped() { [ "$(cat "$last/step")" = "$1" ]; }
cut_off started
check "a new update refuses while one is unfinished" refused --from "$work/package"
check "  and keeps the copy" test "$(cat "$last/volumes/agora_demo/data")" = before
check "--recover goes back" update --recover
check "  data from before" test "$(cat "$work/vol/data")" = before
check "  settings from before" grep -qx DOMAIN=agora.test "$repo/infra/.env"
check "  finished" stepped went-back
check "  room given back" test ! -e "$last/ballast"
cut_off going-back-from-started; echo half >"$work/vol/data"
check "cut off while going back: --recover does it again" update --recover
check "  data from before" test "$(cat "$work/vol/data")" = before
cut_off stopped; echo untouched >"$work/vol/data"; echo half >"$last/volumes/agora_demo/data"
check "cut off while copying: --recover" update --recover
check "  leaves the data alone, the copy was not whole" test "$(cat "$work/vol/data")" = untouched
old_copy
check "--recover after a finished update changes nothing" update --recover
check "  copy kept" kept
cut_off started
check "--recover waits its turn while an update runs" sh -c 'flock "$1/rollback/lock" bash "$2/update.sh" --recover >"$1/out" 2>&1' _ "$work" "$small"
check "  nothing changed" stepped started
cp "$last/settings/infra/.env" "$repo/infra/.env"
mkdir -p "$work/sys/run/systemd/system"; : >"$work/systemctl.log"; old_copy
check "an update with systemd" update --from "$work/package"
check "  switches the recovery timer on" grep -q "enable --now agora-update-recover.timer" "$work/systemctl.log"
check "  and off at the end" sh -c 'tail -n 1 "$1" | grep -q "disable --now agora-update-recover.timer"' _ "$work/systemctl.log"
check "  it runs a copy outside the code, on this folder" grep -q "AGORA_SMALL_DIR=$small" "$work/sys/etc/systemd/system/agora-update-recover.service"
check "  which goes back" sh -c 'echo started >"$1/last/step"; AGORA_SMALL_DIR="$2" bash "$1/recover.sh" --recover >/dev/null && grep -qx went-back "$1/last/step"' _ "$work/rollback" "$small"
rm -rf "$work/sys/run"
# A step that cannot be written (disk full) leaves the old one: an empty one would read as "no copy here".
if [ -c /dev/full ]; then
  old_copy; ln -s /dev/full "$last/.step"
  check "disk full: the step on disk is never empty" sh -c 'UPDATE_CONFIRM=rollback bash "$1/update.sh" --rollback >/dev/null 2>&1; test -s "$2/step"' _ "$small" "$last"
fi

# ---- removal after a week
expire="$work/sys/usr/local/sbin/agora-rollback-expire"
age() { touch -d "$1 days ago" "$last/since"; }
mkdir -p "$work/sys/run/systemd/system"
bash "$work/backup.real" expire-timer >"$work/out" 2>&1
check "timer installed without any backup set-up" grep -q "enable --now agora-rollback-expire.timer" "$work/systemctl.log"
check "  it runs the removal script" grep -q "^ExecStart=/usr/local/sbin/agora-rollback-expire$" "$work/sys/etc/systemd/system/agora-rollback-expire.service"
old_copy; age 6; sh "$expire"
check "6 days old: kept" kept
age 8; sh "$expire"
check "8 days old: removed" test ! -e "$last"
old_copy; rm "$last/since"; touch -d "8 days ago" "$last/volumes"; sh "$expire"
check "a copy from before this change (no date file): removed by its age" test ! -e "$last"
old_copy; age 8; flock "$work/rollback/lock" sh "$expire"
check "not while an update holds the lock" kept
# backup.sh run removes it first, also when backups are not set up (or fail later).
old_copy; age 8
run_backup() { bash "$work/backup.real" run >"$work/out" 2>&1; }
if [ -e /etc/agora/backup.env ]; then echo "SKIP  this machine has backups set up"
else
  check "backup.sh run without set-up fails" test "$(run_backup; echo $?)" = 1
  check "  but has removed the old copy" test ! -e "$last"
fi
rm -rf "$work/sys/run"; mkdir -p "$work/sys/etc/cron.daily"
bash "$work/backup.real" expire-timer >"$work/out" 2>&1
check "no systemd: daily cron entry instead" test -L "$work/sys/etc/cron.daily/agora-rollback-expire"

[ "$fails" = 0 ] && echo "rollback-test: all passed" || { echo "rollback-test: $fails FAILED"; exit 1; }
