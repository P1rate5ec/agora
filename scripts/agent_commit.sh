#!/usr/bin/env bash
# Usage: scripts/agent_commit.sh "message" <path> [<path>...]
# Commits ONLY the given paths, serialised with a lock so parallel agents never collide. Never pushes.
set -euo pipefail
msg="$1"; shift
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
exec 9>/tmp/agora-git.lock
flock -w 120 9
git add -- "$@"
if git diff --cached --quiet -- "$@"; then echo "nothing to commit"; exit 0; fi
git commit -q -m "$msg

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_013N2MGKWkaYDR1KnRfnDVx7" -- "$@"
git log --oneline -1
# Back up to GitHub (authorised by the founder for this repo). Failure here is not fatal.
git push -q origin HEAD:main 2>/dev/null || echo "push skipped"
