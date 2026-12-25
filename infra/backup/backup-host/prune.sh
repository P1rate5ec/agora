#!/usr/bin/env bash
# Human-run on the backup host through the admin instance (127.0.0.1:8001). Applies the retention policy.
# Retention must stay in step with the privacy promise and KEYS_AND_ERASURE.md: see BACKUP_AND_RESTORE.md.
# Usage: RESTIC_REPOSITORY=rest:http://USER:ADMIN_PW@127.0.0.1:8001/USER/agora RESTIC_PASSWORD_FILE=... prune.sh
# The small server prunes its own bucket with it (deploy/small-server/backup.sh). BACKUP_KEEP: other restic --keep options.
set -euo pipefail
: "${RESTIC_REPOSITORY:?}" "${RESTIC_PASSWORD_FILE:?}"
read -r -a keep <<<"${BACKUP_KEEP:---keep-daily 14 --keep-weekly 8 --keep-monthly 3}"
restic forget --group-by tags "${keep[@]}" --prune
[ -n "${PRUNE_SKIP_CHECK:-}" ] || restic check
