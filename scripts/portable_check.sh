#!/usr/bin/env bash
# The scripts people run on their own computer work on a stock Mac (bash 3.2, BSD tools) as well as on Linux:
#   1. none of them uses a construct a stock Mac does not have (list below; scripts/lib/portable.sh has the replacements);
#   2. the replacements behave, also where the GNU tool is missing;
#   3. this machine's bash can parse them all (on a Mac: /bin/bash 3.2).
# Left out: files that only ever run on a Linux server or inside a container.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
fails=0
bad() { echo "FAIL  $1"; fails=$((fails + 1)); }
is() { if [ "$2" = "$3" ]; then echo "ok    $1"; else bad "$1: wanted [$3], got [$2]"; fi; }

files=()
while IFS= read -r f; do files+=("$f"); done < <(git ls-files -co --exclude-standard -- '*.sh' | grep -vE \
  '^(\.claude|\.agent_team|stages|mobile/tools|infra/(deploy|workspace-installs|workspace-templates|postgres)|infra/backup/(restic-check\.sh|backup-host/))')
[ "${#files[@]}" -gt 20 ] || bad "found only ${#files[@]} scripts to check"

# ---- 1. what a stock Mac does not have
banned='declare -A|local -A|mapfile|readarray|\$\{[A-Za-z_]+(,,|\^\^)|wait -n|\|&|&>>'                                   # bash 4
banned="$banned|(^|[^A-Za-z_-])(timeout|flock|fuser|realpath|nproc|setsid|tac|getent) +[-\"\$0-9/]"                        # GNU / Linux tools
banned="$banned|sha(256|512)sum|md5sum|sed -i|readlink -f|stat -c|date (-u )?(-d|--date)|touch (-h )?-d|base64 -w|grep -[a-zA-Z]*P|xargs -d|head -n -|sort -V|-printf"
hits="$(grep -nE "$banned" "${files[@]}" | grep -vE '^scripts/(lib/portable|portable_check)\.sh:' \
  | grep -vE '^[^:]+:[0-9]+:[[:space:]]*#' \
  | grep -vE 'docker (exec|run)' `# inside a Linux container` \
  | grep -vE 'command -v (flock|timeout|sha256sum)' `# has its own fallback` \
  | grep -vE '^scripts/agent_commit\.sh:[0-9]+:  flock -w 120 9$')"
if [ -z "$hits" ]; then echo "ok    ${#files[@]} scripts use nothing a stock Mac lacks"; else
  bad "not on a stock Mac (see scripts/lib/portable.sh):"; echo "$hits"; fi

# ---- 2. the replacements, with whatever this machine has and without the GNU tools
# shellcheck source=lib/portable.sh
. scripts/lib/portable.sh
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
mkdir "$work/bin"
for t in perl sleep sh; do ln -s "$(command -v "$t")" "$work/bin/$t"; done
for where in here stock; do
  t_run() { ( [ "$where" = here ] || PATH="$work/bin"; run_timeout "$@" ); }
  t_run 5 sh -c 'exit 7'; is "run_timeout ($where) passes the exit code on" $? 7
  start=$SECONDS; t_run 1 sh -c 'sleep 30 & wait' ; is "run_timeout ($where) stops the command" $? 124
  [ $((SECONDS - start)) -lt 10 ] || bad "run_timeout ($where) took $((SECONDS - start)) s to stop a command after 1 s"
  is "run_timeout ($where) keeps the output" "$(t_run 5 sh -c 'echo "a  b"')" "a  b"
done
is "date_at" "$(TZ=UTC0 date_at 1700000000 +%Y%m%d%H%M.%S)" 202311142213.20
is "count_lines" "$(printf 'a\nb\n' | count_lines)" 2
printf 12345 >"$work/five"; chmod 000 "$work/five"  # as Caddy keeps its log: size yes, content no
is "file_size" "$(file_size "$work/five")" 5
if command -v python3 >/dev/null 2>&1; then
  # A bare socket, not http.server: that one looks up the machine's name first, which can take minutes on a Mac.
  python3 -c 'import socket, sys, time
s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(5); print(s.getsockname()[1], flush=True); time.sleep(60)' >"$work/port" &
  pid=$!
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -s "$work/port" ] && break; sleep 0.5; done
  port="$(cat "$work/port")"
  up() { python3 -c 'import socket, sys; socket.create_connection(("127.0.0.1", int(sys.argv[1])), 1)' "$port" 2>/dev/null; }
  up || bad "kill_port: the test server did not start"
  kill_port "$port"; sleep 1
  if up; then bad "kill_port leaves the server running"; else echo "ok    kill_port"; fi
  kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
fi

# ---- 3. syntax
for f in "${files[@]}"; do "$BASH" -n "$f" || bad "$f does not parse with bash $BASH_VERSION"; done
echo "ok    parsed with bash $BASH_VERSION"

# ---- 4. names that differ only in capital letters: a Mac's disk (and an import without an ending) takes them for one file
same_name() { sort -u | awk '{ k = tolower($0); if (k in seen) print seen[k] " and " $0; seen[k] = $0 }'; }
is "same_name finds a pair" "$(printf 'a/Terms\na/terms\nb/Terms\n' | LC_ALL=C same_name)" "a/Terms and a/terms"
twins="$(git ls-files | LC_ALL=C same_name; git ls-files web | sed -E 's/\.(tsx|ts|mjs|js)$//' | LC_ALL=C same_name)"
if [ -n "$twins" ]; then bad "names differ only in capital letters: $twins"; else echo "ok    file names stay apart on a Mac"; fi

# The scripts left out above run on a Linux server only (GNU tools are fine there), but a typo in the one that restores
# or updates it must not wait for the day it is needed.
server=0
while IFS= read -r f; do
  head -n 1 "$f" | grep -q bash || continue
  server=$((server + 1)); "$BASH" -n "$f" || bad "$f does not parse with bash $BASH_VERSION"
done < <(git ls-files -co --exclude-standard -- 'infra/deploy/*.sh' 'infra/backup/*.sh')
[ "$server" -gt 10 ] || bad "found only $server server scripts to check"
echo "ok    $server server scripts parse"
[ "$fails" = 0 ] && echo "portable: ok" || { echo "portable: $fails failed"; exit 1; }
