#!/usr/bin/env bash
# Public-repository guard (CI job `public-guard`). This repository is public; working notes that describe open
# weaknesses, owner to-dos or business plans live in the private operations repository (docs/PRIVATE_DOCS.md).
# Fails when such a file comes back, or when tracked files carry personal or real-server details.
# Optional extra literals (one per line, never committed here): env PUBLIC_GUARD_DENYLIST.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
fail=0
private_paths=(
  docs/security/FINDINGS.md docs/security/HARDENING_PLAN.md docs/security/THREAT_MODEL.md
  docs/security/ASVS_L2_MAPPING.md docs/security/DECEPTION.md docs/DEFECTS.md docs/NEEDS_HUMAN.md
  docs/ASSUMPTIONS.md docs/CLAIMS.md docs/VERIFICATION.md docs/business docs/spec docs/surveys
)
for p in "${private_paths[@]}"; do
  if [ -n "$(git ls-files -- "$p")" ]; then echo "public-guard: $p belongs in the private repository"; fail=1; fi
done
for p in $(git ls-files 'docs/security/VERDICT_*' 'docs/security/AUDIT_*' '*.pem' '*.p12' '*.key' '.env' '*/.env'); do
  echo "public-guard: $p must not be committed"; fail=1
done
# Personal mailboxes (exempt: the upstream mobile app's .mailmap and third-party notices, and a test that needs a personal-domain address).
if git grep -nIE '[A-Za-z0-9._%+-]+@(gmail|googlemail|outlook|hotmail|yahoo|icloud|proton(mail)?)\.[a-z]+' \
     -- . ':!mobile/.mailmap' ':!mobile/assets/Pygments/AUTHORS.txt' ':!services/tests/labrefs/test_labrefs.py'; then
  echo "public-guard: personal email address in a tracked file"; fail=1
fi
# Cloud identifiers of real servers.
if git grep -nIE '\.iam\.gserviceaccount\.com|projects/[a-z][a-z0-9-]{4,28}[0-9]/' -- . ':!services/tests/notifications/test_providers.py'; then
  echo "public-guard: cloud project or service-account id"; fail=1
fi
if [ -n "${PUBLIC_GUARD_DENYLIST:-}" ]; then
  while IFS= read -r lit; do
    [ -z "$lit" ] && continue
    if git grep -qIiF -e "$lit" -- .; then echo "public-guard: a denylisted literal is in a tracked file (run locally to see where)"; fail=1; fi
    if grep -qiF -e "$lit" <<<"$(git log -1 --format=%B)"; then echo "public-guard: a denylisted literal is in the last commit message"; fail=1; fi
  done <<< "$PUBLIC_GUARD_DENYLIST"
fi
[ "$fail" = 0 ] && echo "public-guard: ok"
exit "$fail"
