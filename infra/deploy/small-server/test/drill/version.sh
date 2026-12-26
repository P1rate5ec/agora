#!/bin/bash
# version.sh <kind>: make the next version of the code and push it to the pretend origin (inside the pretend server).
set -e; cd /srv/work; git checkout -q main; git fetch -q; git reset -q --hard origin/main
migration() {  # migration <12 hex> <python line>: on top of the newest one
  local head all; all="$(grep -rhoE '^revision(: str)? = .*' services/migrations/versions | grep -oE '[0-9a-f]{12}' | sort)"
  head="$(comm -23 <(echo "$all") <(grep -rhE '^down_revision' services/migrations/versions | grep -oE '[0-9a-f]{12}' | sort -u))"
  printf 'from alembic import op\nrevision = "%s"\ndown_revision = "%s"\nbranch_labels = None\ndepends_on = None\n\n\ndef upgrade():\n    %s\n\n\ndef downgrade():\n    pass\n' \
    "$1" "$head" "$2" >"services/migrations/versions/$1_drill.py"
}
case "$1" in
  new) git rm -rq .; cp -a /srv/trees/new/. . ;;
  loses-members)  # the worst kind: its migration deletes, then the API does not start
    migration badbadbadbad 'op.execute("truncate users cascade")'
    sed -i 's/^from __future__ import annotations$/&\nimport sys\nif "alembic" not in sys.argv[0]:\n    raise SystemExit("drill: this version does not start")/' services/agora/main.py ;;
  bad-migration) migration badbadbadbae 'op.execute("select 1/0")' ;;
  good) echo "$(date +%s)" >>services/agora/drill.txt ;;
esac
git add -A; git commit -qm "$1"; git push -q origin main; git log --oneline -1
