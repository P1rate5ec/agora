#!/usr/bin/env bash
# feature.sh: on checks first, writes the setting for api and worker, and goes back by itself when Agora is not healthy
# afterwards; off always stays off; keys are the same for both. Temp folders and stand-ins for docker, health.sh and the
# Python tool; no Docker, no root. Needs Linux (flock), like the script itself.
# Usage: infra/deploy/small-server/test/feature-test.sh
set -uo pipefail
src="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v flock >/dev/null || { echo "SKIP  no flock here: these scripts run on a Linux server only"; exit 0; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
fails=0
check() { local d="$1"; shift; if "$@"; then echo "PASS  $d"; else echo "FAIL  $d"; tail -n 12 "$work/out"; fails=$((fails + 1)); fi; }
has() { grep -q -- "$1" "$work/out"; }
hasnt() { ! has "$1"; }

mkdir "$work/bin"
export PATH="$work/bin:$PATH" AGORA_ROLLBACK_DIR="$work/rollback" FEATURE_WAIT_SECONDS=20 STUB="$work"
stub() { cat >"$work/bin/$1"; chmod +x "$work/bin/$1"; }
stub id <<'X'
#!/bin/sh
echo 0
X
stub sleep <<'X'
#!/bin/sh
X
# A clock that jumps 10 seconds at each look, so that waiting for a healthy service ends at once.
real_date="$(command -v date)"; export real_date
stub date <<'X'
#!/bin/sh
[ "$*" = +%s ] || exec "$real_date" "$@"
n=$(($(cat "$STUB/clock" 2>/dev/null || echo 0) + 10)); echo "$n" >"$STUB/clock"; echo "$n"
X

small="$work/repo/infra/deploy/small-server"; envs="$work/repo/infra/env"
mkdir -p "$small" "$work/repo/services/agora/modules/vault"
cp "$src/feature.sh" "$small/"
printf '#!/bin/sh\n[ ! -e "$STUB/still-starting" ] || { rm "$STUB/still-starting"; echo "FAIL  API"; exit 1; }\n[ ! -e "$STUB/unhealthy" ] || { echo "FAIL  API"; exit 1; }\necho "ok    API"\n' >"$small/health.sh"
# docker compose: "up" makes the containers read the settings files; "exec" answers from what they read then.
cat >"$small/dc" <<'X'
#!/usr/bin/env bash
envs="$STUB/repo/infra/env"
seen() { cat "$STUB/running/$1.env" "$STUB/running/$1-transitional.env" 2>/dev/null | sed -n "s/^$2=//p" | tail -n 1; }
case "$1" in
  up)
    echo "$*" >>"$STUB/up.log"; rm -rf "$STUB/running"; cp -a "$envs" "$STUB/running"
    if [ -e "$STUB/breaks-when-on" ]; then
      if [ "$(seen api AGORA_FEATURE_VAULT)" = labs ]; then touch "$STUB/unhealthy"; else rm -f "$STUB/unhealthy"; fi
    fi ;;
  logs) [ -e "$STUB/worker-dead" ] || echo "2026 INFO agora.worker worker runs 80 jobs: a, b" ;;
  exec)
    shift 2; own=""; if [ "$1" = -e ]; then own="$2"; shift 2; fi
    svc="$1"; shift 3
    [ ! -e "$STUB/api-down" ] || exit 1
    ch="$(seen "$svc" AGORA_FEATURE_VAULT)"
    case "$1" in
      agora.ops.feature) shift
        case "$1 $2" in
          "needs vault") echo "channel ${ch:-off}"; echo "switch AGORA_FLAG_VAULT"; echo "key AGORA_VAULT_KEY vault" ;;
          "needs "*) echo "there is no module" >&2; exit 2 ;;
          "settings vault") for n in AGORA_FEATURE_VAULT AGORA_FLAG_VAULT AGORA_VAULT_KEY; do echo "$n=$(seen "$svc" $n | cksum | cut -d' ' -f1)"; done ;;
          "preflight vault")
            [ ! -e "$STUB/has-data" ] || echo "  then    data from before that its jobs will look at: 3 rows"
            if [ "$(seen api AGORA_FLAG_VAULT)" = 1 ] || [ "$own" = AGORA_FLAG_VAULT=1 ]; then echo "vault on $4: READY"; else echo "vault on $4: BLOCKED (1)"; exit 1; fi ;;
          "rollback vault") echo "Nothing is deleted." ;;
          "list ") printf 'module now labs next\nvault %s ready -\nseal off ready -\n' "${ch:-off}" ;;
        esac ;;
      *) [ "$ch" = ga ] && echo yes || echo no ;;  # python -c: GET /v1/features as a visitor
    esac ;;
esac
X
chmod +x "$small"/*

fresh() {
  rm -rf "$envs" "$work/running" "$work/rollback" "$work"/{unhealthy,breaks-when-on,worker-dead,api-down,has-data,still-starting,up.log}; mkdir -p "$envs"
  echo AGORA_ROSETTA_SEARCH=auto >"$envs/api.env"; echo "# worker" >"$envs/worker.env"
  printf 'AGORA_VAULT_KEY=same\nAGORA_FLAG_VAULT=1\n' | tee "$envs/api-transitional.env" >"$envs/worker-transitional.env"
  cp -a "$envs" "$work/running"; cp -a "$envs" "$work/original"
}
feature() { bash "$small/feature.sh" "$@" >"$work/out" 2>&1; }
refused() { ! feature "$@"; }
is() { grep -qx "AGORA_FEATURE_VAULT=$1" "$envs/api.env" && grep -qx "AGORA_FEATURE_VAULT=$1" "$envs/worker.env"; }
untouched() { diff -r "$work/original" "$envs" >/dev/null; }
same_keys() { [ "$(grep '^AGORA_VAULT_KEY=' "$envs/api-transitional.env")" = "$(grep '^AGORA_VAULT_KEY=' "$envs/worker-transitional.env")" ]; }
not_restarted() { [ ! -e "$work/up.log" ]; }
renew() { rm -rf "$work/original"; fresh; }

renew
check "on: works" feature on vault labs
check "  set for api and worker" is labs
check "  other settings stay" grep -qx AGORA_ROSETTA_SEARCH=auto "$envs/api.env"
check "  only api and worker restart" grep -q 'up -d --no-deps --no-build --force-recreate api worker$' "$work/up.log"
check "  a wider channel replaces the line" feature on vault ga
check "  one line, not two" test "$(grep -c AGORA_FEATURE_VAULT "$envs/api.env")" = 1
check "status shows it" feature status
check "  and hides what is off" hasnt seal
check "off: works" feature off vault
check "  set for api and worker" is off

renew; sed -i.bak s/FLAG_VAULT=1/FLAG_VAULT=0/ "$envs"/*-transitional.env; rm -f "$envs"/*.bak; rm -rf "$work/running" "$work/original"; cp -a "$envs" "$work/running"; cp -a "$envs" "$work/original"
check "blocked by the check: refuses" refused on vault
check "  nothing changed" untouched
check "  nothing restarted" not_restarted
check "  --own-switch sets the switch too" feature on vault --own-switch
check "  where the service reads it last" grep -qx AGORA_FLAG_VAULT=1 "$envs/api-transitional.env"

renew; touch "$work/breaks-when-on"
check "unhealthy after on: fails" refused on vault
check "  says so" has "NOT SWITCHED ON"
check "  the settings are as before" untouched
check "  and they run" test "$(grep -c . "$work/up.log")" = 2
renew; touch "$work/worker-dead"
check "worker does not start: fails" refused on vault
check "  the settings are as before" untouched
renew; touch "$work/unhealthy"
check "unhealthy before on: refuses" refused on vault
check "  nothing changed" untouched

renew; touch "$work/still-starting"
check "just restarted: waits instead of refusing" feature on vault

renew; feature on vault; touch "$work/unhealthy" "$work/api-down"
check "off while the API is down: reports it" refused off vault
check "  but it is off" is off

renew; echo AGORA_VAULT_KEY=other >"$envs/worker-transitional.env"; echo AGORA_FLAG_VAULT=1 >>"$envs/worker-transitional.env"; rm -rf "$work/running"; cp -a "$envs" "$work/running"
check "api and worker have different keys: refuses" refused on vault
check "  names the setting, not the value" has AGORA_VAULT_KEY
check "  no value shown" hasnt other
touch "$work/has-data"
check "  keys: does not choose one when there is data" refused keys vault
rm "$work/has-data"
check "  keys: without data it makes them the same" feature keys vault
check "  same" same_keys
renew; for f in api worker; do printf 'AGORA_VAULT_KEY=\nAGORA_FLAG_VAULT=1\n' >"$envs/$f-transitional.env"; done
check "keys: fills an empty one" feature keys vault
check "  same for both" same_keys
check "  not empty" grep -q '^AGORA_VAULT_KEY=.\{40,\}' "$envs/api-transitional.env"
key="$(grep '^AGORA_VAULT_KEY=' "$envs/api-transitional.env")"; feature keys vault
check "  and never replaces it" test "$key" = "$(grep '^AGORA_VAULT_KEY=' "$envs/api-transitional.env")"

mkdir -p "$work/new/env"; cp -r "$src/../../scripts" "$work/new/"; cp "$src/../../.env.example" "$work/new/"; cp "$src"/../../env/*.example "$work/new/env/"
(cd "$work/new" && ./scripts/gen-secrets.sh >"$work/out" 2>&1)
check "a new server: one value for a key that several files have" test "$(cat "$work/new"/env/*.env | grep '^AGORA_HOUSEEXAM_MASTER_KEY=..' | sort -u | wc -l)" -eq 1

renew
check "unknown feature: refuses" refused on nosuch
check "  nothing changed" untouched
check "unknown channel: refuses" refused on vault everybody
check "bad name: refuses" refused on '../x'
exec 7>"$work/rollback/lock"; flock 7
check "during an update: refuses" refused on vault
exec 7>&-

echo; if [ "$fails" = 0 ]; then echo "all good"; else echo "$fails failed"; exit 1; fi
exit "$fails"
