# shellcheck shell=bash
# Small helpers for the developer scripts, so they run on a stock Mac as well as on Linux. Source it; do not execute.
# macOS ships bash 3.2 (no associative arrays, no mapfile, "${empty[@]}" fails under `set -u`) and BSD tools (no
# timeout, flock, sha256sum, `stat -c`, `date -d`, `sed -i` without a suffix). `scripts/ci_local.sh portable` checks
# that the developer scripts keep to this.

# run_timeout <seconds> <command...>: like GNU `timeout`, also without it: exit 124 when the time is up.
run_timeout() {
  if command -v timeout >/dev/null 2>&1; then timeout "$@"; return; fi
  if command -v gtimeout >/dev/null 2>&1; then gtimeout "$@"; return; fi
  # The command gets its own process group, so what it started goes too; KILL follows if TERM is ignored for 10 s.
  perl -e '
    use POSIX ":sys_wait_h";
    my $limit = shift; my $pid = fork; die "fork: $!" unless defined $pid;
    if (!$pid) { setpgrp(0, 0); exec { $ARGV[0] } @ARGV; print STDERR "$ARGV[0]: $!\n"; exit 127; }
    setpgrp($pid, $pid);
    my $stop = sub {
      my $code = shift; kill "TERM", -$pid;
      for (1 .. 100) { exit $code if waitpid($pid, WNOHANG) == $pid; select undef, undef, undef, 0.1; }
      kill "KILL", -$pid; waitpid $pid, 0; exit $code;
    };
    $SIG{ALRM} = sub { $stop->(124) }; $SIG{INT} = sub { $stop->(130) }; $SIG{TERM} = sub { $stop->(143) };
    alarm $limit; waitpid $pid, 0;
    exit($? & 127 ? 128 + ($? & 127) : $? >> 8);' "$@"
}

# kill_port <port>: stop whatever listens on that local TCP port (macOS fuser knows no ports, Linux may lack lsof) and wait
# until it is gone: a web server that still holds open connections lingers after TERM, so KILL follows after 5 s.
kill_port() {
  local pid pids
  if command -v lsof >/dev/null 2>&1; then pids="$(lsof -ti "tcp:$1" -sTCP:LISTEN 2>/dev/null || true)"
  else pids="$(fuser "$1/tcp" 2>/dev/null || true)"; fi
  for pid in $pids; do kill "$pid" 2>/dev/null || true; done
  for pid in $pids; do
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -9 "$pid" 2>/dev/null || true
  done
}

# date_at <epoch seconds> <+format>: format a point in time (GNU `date -d @N`, BSD `date -r N`).
date_at() { date -d "@$1" "$2" 2>/dev/null || date -r "$1" "$2"; }

# count_lines: `wc -l` without the leading blanks BSD prints.
count_lines() { wc -l | tr -d ' '; }

# file_size <file>: bytes, also of a file this user may not read (GNU `stat -c %s`, BSD `stat -f %z`).
file_size() { [ -e "$1" ] && { stat -c %s "$1" 2>/dev/null || stat -f %z "$1"; }; }
