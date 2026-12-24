#!/usr/bin/env bash
# Test of ../log-cleanup.sh on a temp folder: what goes, what stays, what it refuses. No Docker, no root.
set -uo pipefail
job="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/log-cleanup.sh"
# shellcheck source=../../../scripts/lib/portable.sh
. "$(dirname "$job")/../../scripts/lib/portable.sh"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
fails=0
check() { local d="$1"; shift; if "$@"; then echo "PASS  $d"; else echo "FAIL  $d"; fails=$((fails + 1)); fi; }
gone() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
refuses() { ! "$job" "$@" >/dev/null 2>&1; }
stamp() { date_at "$(($(date +%s) - $1 * 86400))" +%Y%m%d%H%M.%S; }  # that many days ago, for touch -t
old() { mkdir -p "$(dirname "$2")"; echo line >"$2"; touch -t "$(stamp "$1")" "$2"; }

L="$work/data/logs"
old 13 "$L/access-2026-11-01T00-00-00.000.log.gz"        # older Caddy's naming
old 13 "$L/access-2026-11-01T00-00-00.000-time.log.gz"   # today's naming
old 13 "$L/access-2026-11-01T00-00-00.000-size.log"      # rolled, not compressed yet
old 11 "$L/access-2026-11-03T00-00-00.000-time.log.gz"
old 13 "$L/other.log"; old 13 "$L/access.txt"; old 13 "$L/deeper/access-old.log.gz"
old 13 "$work/data/caddy/certificates/access-old.log"; old 13 "$work/data/outside.log"
ln -s "$work/data/outside.log" "$L/access-link.log"; touch -h -t "$(stamp 13)" "$L/access-link.log"
echo line >"$L/access.log"
"$job" "$L" >/dev/null; check "runs" test $? = 0
check "old rolled file, older naming: deleted" gone "$L/access-2026-11-01T00-00-00.000.log.gz"
check "old rolled file, current naming: deleted" gone "$L/access-2026-11-01T00-00-00.000-time.log.gz"
check "old rolled file, not compressed: deleted" gone "$L/access-2026-11-01T00-00-00.000-size.log"
check "11 days old: kept" test -f "$L/access-2026-11-03T00-00-00.000-time.log.gz"
check "live file in use: kept" test -s "$L/access.log"
for f in "$L/other.log" "$L/access.txt" "$L/deeper/access-old.log.gz" "$work/data/caddy/certificates/access-old.log" \
         "$work/data/outside.log" "$L/access-link.log"; do check "not its business: ${f#"$work/data/"}" test -e "$f"; done

touch -t "$(stamp 3)" "$L/access.log"; "$job" "$L" >/dev/null
check "live file idle for 3 days: set aside" gone "$L/access.log"
check "its lines are still there" test "$(cat "$L"/access-idle-*.log)" = line
touch -t "$(stamp 13)" "$L"/access-idle-*.log; "$job" "$L" >/dev/null
check "and deleted when 12 days old" test -z "$(ls "$L" | grep idle)"
old 20 "$L/access.log"; "$job" "$L" >/dev/null
check "live file idle for 20 days: gone in one run" test -z "$(ls "$L" | grep -E '^access(-idle.*)?\.log$')"
: >"$L/access.log"; touch -t "$(stamp 20)" "$L/access.log"; "$job" "$L" >/dev/null
check "empty live file: left alone" test -f "$L/access.log"

ln -s "$L" "$work/logs"; old 13 "$work/data/notlogs/access-old.log"
check "refuses a link to a logs folder" refuses "$work/logs"
check "refuses a folder with another name" refuses "$work/data/notlogs"
check "and leaves it as it was" test -f "$work/data/notlogs/access-old.log"
check "refuses a relative path" refuses logs
check "refuses a missing folder" refuses "$work/none/logs"
check "refuses extra arguments" refuses "$L" "$L"
check "refuses an empty argument" refuses ""
[ "$fails" = 0 ] && echo "LOG CLEANUP TEST PASSED" || { echo "LOG CLEANUP TEST: $fails failed"; exit 1; }
