#!/usr/bin/env bash
# Applies the GROUP'S upload rules to each new file. Runs on the group's server; Agora scans nothing.
# Rules come from /etc/agora/upload-rules.json (set by the group, changed by vote, applied by an admin).
set -uo pipefail
RULES=${AGORA_RULES_FILE:-/etc/agora/upload-rules.json}
ROOT=${AGORA_WORKSPACE_ROOT:-/srv/workspace}
QUARANTINE=$ROOT/.quarantine
mkdir -p "$QUARANTINE" || exit 1   # fails while the encrypted volume is locked: agora-unlock starts this again
rule() { jq -r --arg r "$1" '.rules | index($r) != null' "$RULES"; }
stamp() { stat -c '%i:%s:%y' "$1" 2>/dev/null || stat -f '%i:%z:%Fm' "$1" 2>/dev/null || true; }  # GNU, BSD
# Our own rewrites raise new events. A file that looks exactly as we left it is skipped, or this would never end.
# One line per file, `<stamp> <path>` (a list, not a map: this also runs on the bash 3.2 of a Mac).
SEEN=$'\n' SEEN_N=0

quarantine() {  # never over a file of the same name that is already held back
  local to n=0
  to=$QUARANTINE/$(basename -- "$1")
  while [ -e "$to" ]; do n=$((n + 1)); to="$QUARANTINE/$(basename -- "$1").~$n~"; done
  mv -- "$1" "$to" && logger -t agora-upload "$2"
}

process() {
  local f=$1 rc
  [ -f "$f" ] || return 0
  case "$SEEN" in *$'\n'"$(stamp "$f") $f"$'\n'*) return 0 ;; esac
  if [ "$(rule malware_scan)" = "true" ]; then
    clamdscan --fdpass --no-summary "$f" >/dev/null 2>&1; rc=$?
    if [ "$rc" = 1 ]; then quarantine "$f" "quarantined one file (malware rule)"; return 0; fi
    if [ "$rc" != 0 ]; then quarantine "$f" "quarantined one file (it could not be scanned)"; return 0; fi
  fi
  if [ "$(rule strip_metadata)" = "true" ]; then
    mat2 --inplace "$f" >/dev/null 2>&1 || true   # location data, author names, etc.
  fi
  if [ "$(rule redact_personal_data)" = "true" ]; then
    case "$f" in *.txt|*.md|*.csv|*.tsv|*.json)
      # Best-effort: e-mail addresses and phone-like numbers only. Not a guarantee of anonymisation.
      sed -i.agora-old -E 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/[email redacted]/g; s/\+?[0-9][0-9 ()-]{7,}[0-9]/[number redacted]/g' "$f" \
        && rm -f -- "$f.agora-old" ;;
    esac
  fi
  if [ "$SEEN_N" -ge 5000 ]; then SEEN=$'\n' SEEN_N=0; fi
  SEEN+="$(stamp "$f") $f"$'\n'; SEEN_N=$((SEEN_N + 1))
}

if [ "${1:-}" = "--stdin" ]; then  # tests: file names instead of a watch
  while read -r f; do process "$f"; done
  exit 0
fi
WATCH=("$ROOT/incoming") LIMIT=()
if [ -d "$ROOT/nextcloud/data" ]; then WATCH+=("$ROOT/nextcloud/data")
elif grep -q nextcloud /opt/agora/docker-compose.yml 2>/dev/null; then LIMIT=(timeout 60)  # not there yet: look again
fi
while read -r f; do process "$f"; done < <(
  ${LIMIT[@]+"${LIMIT[@]}"} inotifywait -m -r -e close_write -e moved_to --format '%w%f' "${WATCH[@]}" 2>/dev/null)
exit 1   # the watch ended: systemd starts it again (Restart=always)
