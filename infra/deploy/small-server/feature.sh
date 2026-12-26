#!/usr/bin/env bash
# Switch one feature of Agora on or off on the small server. About a minute; members only notice a short pause.
#   sudo infra/deploy/small-server/feature.sh list                     every feature and what it still needs
#   sudo infra/deploy/small-server/feature.sh status [feature]         what is on now; with a feature: its full check
#   sudo infra/deploy/small-server/feature.sh on <feature> [channel]   labs (default: staff and testers), alpha, beta, ga (everybody)
#   sudo infra/deploy/small-server/feature.sh off <feature>            nothing is deleted; it can come back later
#   sudo infra/deploy/small-server/feature.sh keys <feature>           make the random keys it needs, if they are missing
# "on" checks first and changes nothing when something is missing. If Agora is not healthy afterwards it puts the
# settings back by itself. "off" always stays off, also when the check after it fails. Option for "on":
# --own-switch also sets the feature's own switch (AGORA_FLAG_...); those wait for a decision, often a lawyer's.
# Settings: infra/env/*.env. How a feature goes from labs to everybody: docs/RELEASE.md.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; INFRA="$(cd "$HERE/../.." && pwd)"; ENVS="$INFRA/env"
BASE="${AGORA_ROLLBACK_DIR:-/var/lib/agora-rollback}"; COPY="$BASE/feature"
WAIT="${FEATURE_WAIT_SECONDS:-240}"
die() { echo "$*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }
usage() { sed -n '2,13p' "$0" | cut -c3-; exit 2; }
ask() { "$HERE/dc" exec -T "$@"; }   # ask [-e NAME=value] <service> <command...>
tool() { ask api python -m agora.ops.feature "$@"; }

# The value a service sees: its files are read in this order and the last one wins (docker-compose.yml, env_file).
files_of() { printf '%s\n' "$ENVS/$1.env" "$ENVS/$1-transitional.env"; }
put() {  # put <service> <NAME> <value>: into the last file that has the name, else the first
  local f target="$ENVS/$1.env" tmp
  while IFS= read -r f; do if [ -f "$f" ] && grep -q "^$2=" "$f"; then target="$f"; fi; done < <(files_of "$1")
  [ -f "$target" ] || { : >"$target"; chmod 600 "$target"; }
  tmp="$(mktemp "$ENVS/.feature.XXXXXX")"
  { grep -v "^$2=" "$target" || true; printf '%s=%s\n' "$2" "$3"; } >"$tmp"
  cat "$tmp" >"$target"; rm -f "$tmp"   # keeps the owner and the mode of the file
}
get() {  # get <service> <NAME>
  local f v="" line
  while IFS= read -r f; do
    [ -f "$f" ] || continue
    line="$(grep "^$2=" "$f" | tail -n 1 || true)"; [ -z "$line" ] || v="${line#*=}"
  done < <(files_of "$1")
  printf '%s' "$v"
}
put_all() {  # api, worker, and the split-out workers when their files exist
  local s
  put api "$1" "$2"; put worker "$1" "$2"
  for s in payments-worker workspace-worker exec-worker; do if [ -f "$ENVS/$s.env" ]; then put "$s" "$1" "$2"; fi; done
}

restart() { SINCE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"; "$HERE/dc" up -d --no-deps --no-build --force-recreate api worker; }
answers() {  # answers <module> <channel>: the running service says so itself
  local seen
  [ "$(tool needs "$1" 2>/dev/null | sed -n 's/^channel //p' | tr -d '\r')" = "$2" ] || return 1
  # What a visitor without an account may see: the feature only when it is open to everybody.
  seen="$(ask api python -c 'import json,sys,urllib.request as u
print("yes" if sys.argv[1] in json.load(u.urlopen("http://127.0.0.1:8000/v1/features", timeout=10))["modules"] else "no")' "$1" 2>/dev/null | tr -d '\r')"
  if [ "$2" = ga ]; then [ "$seen" = yes ]; else [ "$seen" = no ]; fi
}
worker_runs() { "$HERE/dc" logs --no-log-prefix --since "$SINCE" worker 2>&1 | grep -q 'worker runs [0-9]* jobs'; }
good() {  # good <module> <channel>: within WAIT seconds
  local until=$(($(date +%s) + WAIT)) why=""
  while :; do
    if ! worker_runs; then why="the worker has not started its jobs"
    elif ! answers "$1" "$2"; then why="the API does not say that $1 is on '$2'"
    elif ! "$HERE/health.sh" --services >"$COPY/health.log" 2>&1; then why="$(grep FAIL "$COPY/health.log" | head -n 5 || true)"
    else return 0; fi
    if [ "$(date +%s)" -ge "$until" ]; then echo "NOT GOOD: $why"; return 1; fi
    sleep 5
  done
}
well() {  # well <seconds>: every service answers within that time (right after a restart they need a moment)
  local until=$(($(date +%s) + $1))
  until "$HERE/health.sh" --services >"$COPY/health.log" 2>&1; do
    [ "$(date +%s)" -lt "$until" ] || { grep FAIL "$COPY/health.log" || true; return 1; }
    sleep 5
  done
}
settings_back() {
  local f
  for f in "$COPY"/env/*.env; do if [ -f "$f" ]; then cat "$f" >"$ENVS/$(basename "$f")"; fi; done
  for f in "$ENVS"/*.env; do [ -f "$COPY/env/$(basename "$f")" ] || rm -f "$f"; done   # files this run made
}
go_back() {  # go_back <module> <channel before>
  trap '' INT TERM HUP; set +e
  say "putting the settings from before back"
  settings_back || die "COULD NOT PUT THE SETTINGS BACK; they are in $COPY/env. Copy them to $ENVS, then: $HERE/dc up -d api worker"
  restart
  good "$1" "$2" || die "THE OLD SETTINGS ARE BACK BUT AGORA IS NOT HEALTHY: look at $HERE/health.sh and $HERE/dc logs api worker"
  die "NOT SWITCHED ON. Everything is as it was before."
}

agree() {  # api and worker must hold the same settings, or one cannot read what the other wrote
  local a w
  a="$(tool settings "$1" | tr -d '\r')"; w="$(ask worker python -m agora.ops.feature settings "$1" | tr -d '\r')"
  [ "$a" = "$w" ] && return 0
  diff <(echo "$a") <(echo "$w") | sed -n 's/^[<>] \(AGORA_[A-Z0-9_]*\)=.*/\1/p' | sort -u
  return 1
}

no_data() {  # nothing was stored under either of two different keys, so one of them may be replaced
  local seen; seen="$(tool preflight "$1" --channel labs 2>/dev/null)" || true
  grep -q "^$1 on labs: " <<<"$seen" && ! grep -q 'data from before' <<<"$seen" && ! grep -q 'could not be read' <<<"$seen"
}
make_keys() {
  local what name owner mine theirs changed=0 list
  list="$(tool needs "$1" | tr -d '\r')" || die "the API does not answer; nothing was changed"
  while read -r what name owner; do
    [ "$what" = key ] || continue
    mine="$(get api "$name")"; theirs="$(get worker "$name")"
    if [ -n "$mine" ] && [ "$mine" = "$theirs" ]; then echo "ok    $name is set"; continue; fi
    if [ -n "$mine" ] && [ -n "$theirs" ] && ! no_data "$owner"; then
      die "$name differs between api and worker and $owner has data already: find out which one it was stored under first"
    fi
    [ -n "$mine" ] || mine="${theirs:-$(openssl rand -base64 32)}"
    put_all "$name" "$mine"; changed=1; echo "set   $name"
  done <<<"$list"
  [ "$changed" = 0 ] && return
  say "restarting api and worker"; restart
  well "$WAIT" || die "THE KEYS ARE SET, but Agora is not healthy: look at $HERE/health.sh and $HERE/dc logs api worker"
  echo "Make a backup now, it holds these keys too: sudo $HERE/backup.sh run"
}

main() {
  local cmd="${1:-}" module channel own=0 now switch="" differ
  [ -n "$cmd" ] || usage
  shift; local args=()
  for a in "$@"; do case "$a" in --own-switch) own=1 ;; -*) usage ;; *) args+=("$a") ;; esac; done
  module="${args[0]:-}"; channel="${args[1]:-labs}"
  [[ "$module" =~ ^[a-z0-9_]*$ ]] || die "no such feature: $module"
  [ "$(id -u)" = 0 ] || die "run it with sudo"
  case "$cmd" in
    list) tool list; exit ;;
    status)
      if [ -z "$module" ]; then tool list | awk '$1 == "first," || $2 != "off"'; echo "(everything else is off)"; exit; fi
      now="$(tool needs "$module" | tr -d '\r' | sed -n 's/^channel //p')"; [ -n "$now" ] || exit 2
      echo "$module is on '$now'."; [ "$now" = off ] || channel="${args[1]:-$now}"
      tool preflight "$module" --channel "$channel" || true; exit ;;
    on|off|keys) [ -n "$module" ] || usage ;;
    *) usage ;;
  esac
  case "$channel" in labs|alpha|beta|ga) ;; *) die "channel is labs, alpha, beta or ga" ;; esac
  mkdir -p "$BASE"; chmod 700 "$BASE"
  exec 8>"$BASE/lock"; flock -n 8 || die "an update or another switch is running"
  mkdir -p "$COPY"; chmod 700 "$COPY"
  if [ "$cmd" = keys ]; then make_keys "$module"; exit; fi

  if [ "$cmd" = off ]; then
    # Works on the settings alone: it is also the way out when the API does not even start.
    if now="$(tool rollback "$module" 2>/dev/null)"; then echo "$now" | sed -n '/^These need it/p;/^Nothing is deleted/p;/^Still running/p'
    elif [ ! -d "$INFRA/../services/agora/modules/$module" ]; then die "no such feature: $module"; fi
    [ "$(tool needs "$module" 2>/dev/null | tr -d '\r' | sed -n 's/^channel //p')" != core ] || die "$module is part of the core: it cannot be switched off"
    put_all "AGORA_FEATURE_$(tr '[:lower:]' '[:upper:]' <<<"$module")" off
    say "restarting api and worker"; restart
    good "$module" off || die "$module IS OFF IN THE SETTINGS, but Agora is not healthy: look at $HERE/health.sh and $HERE/dc logs api worker"
    echo "OFF. $module is switched off and Agora is healthy."
    exit
  fi

  say "checks"
  well 60 || die "Agora is not healthy now, so a change could not be judged. Repair it first. Nothing was changed."
  now="$(tool needs "$module" | tr -d '\r')" || die "nothing was changed"
  switch="$(sed -n 's/^switch //p' <<<"$now")"; now="$(sed -n 's/^channel //p' <<<"$now")"
  if [ "$own" = 1 ] && [ -n "$switch" ]; then ask -e "$switch=1" api python -m agora.ops.feature preflight "$module" --channel "$channel" || die "Nothing was changed."
  else tool preflight "$module" --channel "$channel" || die "Nothing was changed. The lines to set: $HERE/dc exec api python -m agora.ops.feature plan $module --channel $channel"; fi
  differ="$(agree "$module")" || die "api and worker have different values for: $(tr '\n' ' ' <<<"$differ")- they must be the same ($HERE/feature.sh keys $module can repair random keys). Nothing was changed."

  rm -rf "$COPY/env"; cp -a "$ENVS" "$COPY/env"
  trap 'go_back "$module" "$now"' INT TERM HUP
  if [ "$own" = 1 ] && [ -n "$switch" ]; then put_all "$switch" 1; fi
  put_all "AGORA_FEATURE_$(tr '[:lower:]' '[:upper:]' <<<"$module")" "$channel"
  say "restarting api and worker"
  restart || go_back "$module" "$now"
  good "$module" "$channel" || go_back "$module" "$now"
  trap - INT TERM HUP
  echo "ON. $module is on '$channel' and Agora is healthy. To take it back: sudo $HERE/feature.sh off $module"
}
main "$@"; exit
