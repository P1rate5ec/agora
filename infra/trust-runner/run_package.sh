#!/usr/bin/env bash
# Reference Traveling Analysis runner (design artefact; written and shell-linted, NOT yet run on real data).
# Runs a sealed analysis package next to the data owner's data, inside the owner's own workspace:
#   - verifies the archive against the sealed sha256 before anything else
#   - no network (--network none), read-only root fs, read-only data and code mounts
#   - non-root (nobody), all capabilities dropped, no-new-privileges, pid limit
#   - CPU / memory / wall-clock limits
#   - the result is the program's stdout, capped at --max-output-bytes while it is produced
# The owner then uploads result.json to Agora, where schema checks, small-cell suppression and the owner's
# human approval happen before anything is released.
#
# Usage:
#   run_package.sh --archive pkg.tar.gz --sha256 <hex> --data /srv/datasets/heldout --out /srv/ta-out/<job> \
#     --language python --entrypoint score.py [--image python:3.12-slim] [--cpus 2] [--memory 4g] \
#     [--timeout 1800] [--max-output-bytes 1000000]
set -euo pipefail

archive="" sha="" data="" out="" language="python" entry="" image=""
cpus="2" memory="4g" timeout_s="1800" max_out="1000000"

die() { echo "trust-runner: $*" >&2; exit 2; }
# This file is handed out on its own, so it brings what a Mac lacks: sha256sum and timeout (stock macOS has shasum and perl).
sha256_of() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
limited() {  # limited <seconds> <command...>: exit 124 when the time is up (the container itself is killed below)
  if command -v timeout >/dev/null 2>&1; then timeout --kill-after=10 "$@"; return; fi
  perl -e 'use POSIX ":sys_wait_h"; my $s = shift; my $p = fork; die "fork: $!" unless defined $p;
    if (!$p) { exec { $ARGV[0] } @ARGV; exit 127 }
    $SIG{ALRM} = sub {
      kill "TERM", $p;
      for (1 .. 100) { exit 124 if waitpid($p, WNOHANG) == $p; select undef, undef, undef, 0.1 }
      kill "KILL", $p; waitpid $p, 0; exit 124;
    };
    alarm $s; waitpid $p, 0; exit($? & 127 ? 128 + ($? & 127) : $? >> 8);' "$@"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --archive) archive="$2"; shift 2 ;;
    --sha256) sha="$2"; shift 2 ;;
    --data) data="$2"; shift 2 ;;
    --out) out="$2"; shift 2 ;;
    --language) language="$2"; shift 2 ;;
    --entrypoint) entry="$2"; shift 2 ;;
    --image) image="$2"; shift 2 ;;
    --cpus) cpus="$2"; shift 2 ;;
    --memory) memory="$2"; shift 2 ;;
    --timeout) timeout_s="$2"; shift 2 ;;
    --max-output-bytes) max_out="$2"; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[ -f "$archive" ] || die "--archive must be a file"
[ -d "$data" ] || die "--data must be a directory"
[ -n "$out" ] || die "--out is required"
[[ "$sha" =~ ^[0-9a-f]{64}$ ]] || die "--sha256 must be 64 lowercase hex characters"
[[ "$entry" =~ ^[A-Za-z0-9_./-]{1,200}$ ]] && [[ "$entry" != /* ]] && [[ "$entry" != *..* ]] \
  || die "--entrypoint must be a relative path inside the archive"
[[ "$timeout_s" =~ ^[0-9]+$ && "$max_out" =~ ^[0-9]+$ ]] || die "--timeout and --max-output-bytes must be integers"

case "$language" in
  python) image="${image:-python:3.12-slim}"; cmd=(python -I "/code/$entry") ;;
  r) image="${image:-r-base:4.4.1}"; cmd=(Rscript --vanilla "/code/$entry") ;;
  julia) image="${image:-julia:1.10}"; cmd=(julia --startup-file=no "/code/$entry") ;;
  *) die "language must be python, r or julia" ;;
esac

# 1. The archive must be exactly what was sealed.
actual="$(sha256_of "$archive")"
[ "$actual" = "$sha" ] || die "archive hash $actual does not match the sealed hash"

# 2. Unpack safely: refuse absolute paths, parent references and links.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/code" "$out"
if tar -tzvf "$archive" | awk '{print $1}' | grep -q '^[lhcbps]'; then die "archive contains links or special files"; fi
if tar -tzf "$archive" | grep -Eq '(^/|(^|/)\.\.(/|$))'; then die "archive contains unsafe paths"; fi
tar -xzf "$archive" -C "$work/code" --no-same-owner --no-same-permissions
[ -f "$work/code/$entry" ] || die "entrypoint not found in archive"
chmod -R a+rX "$work/code"

# 3. Run sealed off. stdout is the result (capped while produced); stderr goes to a local, truncated log.
name="ta-$(date +%s)-$$"
set +e
limited "$timeout_s" docker run --rm --name "$name" \
  --network none \
  --read-only --tmpfs /tmp:rw,noexec,nosuid,size=256m \
  --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges \
  --pids-limit 256 --cpus "$cpus" --memory "$memory" --memory-swap "$memory" \
  --env HOME=/tmp --env NO_PROXY='*' \
  -v "$work/code:/code:ro" -v "$data:/data:ro" \
  "$image" "${cmd[@]}" \
  2> >(head -c 65536 > "$out/stderr.log") | head -c "$((max_out + 1))" > "$out/result.json"
status=("${PIPESTATUS[@]}")
set -e
docker kill "$name" >/dev/null 2>&1 || true

if [ "${status[0]}" = "124" ] || [ "${status[0]}" = "137" ]; then die "time limit of ${timeout_s}s reached"; fi
[ "${status[0]}" = "0" ] || die "analysis exited with status ${status[0]}"
size="$(wc -c < "$out/result.json" | tr -d ' ')"
if [ "$size" -gt "$max_out" ]; then rm -f "$out/result.json"; die "output exceeds ${max_out} bytes"; fi
sha256_of "$out/result.json" > "$out/result.sha256"
echo "trust-runner: ok, ${size} bytes in $out/result.json (review it, then upload to Agora for checks and approval)"
