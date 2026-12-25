#!/usr/bin/env bash
# Usage: scripts/agent_commit.sh "message" <path> [<path>...]
# Commits ONLY the given paths on the current branch, serialised with a lock so parallel agents never collide.
# Never pushes, and refuses to commit on main: work reaches main through a reviewed pull request.
# Optional: AGENT_COMMIT_TRAILER adds trailer lines (for example Co-Authored-By) to the message.
set -euo pipefail
if [ "$#" -lt 2 ]; then echo "usage: scripts/agent_commit.sh \"message\" <path> [<path>...]" >&2; exit 2; fi
msg="$1"; shift
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
branch="$(git symbolic-ref --quiet --short HEAD || true)"
case "$branch" in
  main|master) echo "agent_commit: refusing to commit on $branch; switch to a work branch first" >&2; exit 1 ;;
  "") echo "agent_commit: no branch is checked out; switch to a work branch first" >&2; exit 1 ;;
esac
if command -v flock >/dev/null 2>&1; then
  exec 9>/tmp/agora-git.lock
  flock -w 120 9
else  # macOS has no flock: a folder is the lock (mkdir is atomic); one whose owner is gone is taken over
  lock=/tmp/agora-git.lock.d; tries=0
  until mkdir "$lock" 2>/dev/null; do
    owner="$(cat "$lock/pid" 2>/dev/null || true)"
    if [ -n "$owner" ] && ! kill -0 "$owner" 2>/dev/null; then rm -rf "$lock"; continue; fi
    tries=$((tries + 1))
    [ "$tries" -le 120 ] || { echo "agent_commit: another commit holds $lock" >&2; exit 1; }
    sleep 1
  done
  trap 'rm -rf "$lock"' EXIT
  echo $$ >"$lock/pid"
fi
git add -- "$@"
if git diff --cached --quiet -- "$@"; then echo "nothing to commit"; exit 0; fi
if [ -n "${AGENT_COMMIT_TRAILER:-}" ]; then msg="$msg

$AGENT_COMMIT_TRAILER"; fi
git commit -q -m "$msg" -- "$@"
git log --oneline -1
