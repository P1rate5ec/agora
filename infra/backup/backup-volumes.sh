#!/usr/bin/env bash
# Encrypted archives of file data: chat engine data (settings, secrets, local uploads), MinIO objects, Caddy state.
# tar -> age -> restic. No restic-level deduplication (age output is random); acceptable for the small volumes, see
# BACKUP_AND_RESTORE.md for the object-store alternative. UNTESTED against real servers.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
need docker; need restic; need age; need tar
require_var RESTIC_REPOSITORY; require_var BACKUP_VOLUMES

stamp="$(backup_stamp)"
ensure_repo  # the volumes timer may be the first job ever to reach a new repository
for vol in $BACKUP_VOLUMES; do
  mp="$(docker volume inspect -f '{{ .Mountpoint }}' "$vol")"
  [ -d "$mp" ] || { echo "volume $vol not found" >&2; exit 1; }
  log "volume $vol"
  # Caddy's access logs stay out: they are deleted within 14 days, and an append-only backup would keep them for months.
  # The chat engine's own nightly dumps (unencrypted, on the same volume) stay out too: backup-postgres.sh has the data.
  skip=(); case "$vol" in *caddy-data) skip=(--exclude=./logs) ;; *zulip-data) skip=(--exclude=./backups) ;; esac
  # --numeric-owner keeps ids for a faithful restore; the mountpoint is root-readable only.
  # The services keep running: tar's exit 1 ("file changed" / "removed before we read it") is normal, 2 is an error.
  { tar --numeric-owner -C "$mp" ${skip[@]+"${skip[@]}"} -cf - . || [ $? = 1 ]; } | stream_to_restic "vol-$vol" "$vol-$stamp.tar.age"
done

write_metric volumes
log "volume backup complete"
