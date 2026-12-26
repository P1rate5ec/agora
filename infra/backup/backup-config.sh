#!/usr/bin/env bash
# Encrypted archive of the settings and secrets a restore needs (BACKUP_CONFIG_FILES, paths under BACKUP_CONFIG_DIR):
# tar -> age -> restic, tag "config". Without these files the databases restore, but nothing that Agora encrypted can be
# read and no service can sign in to another. Only the offline recovery key opens it, like every other backup.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
need restic; need age; need tar
require_var RESTIC_REPOSITORY; require_var BACKUP_CONFIG_DIR; require_var BACKUP_CONFIG_FILES

ensure_repo
files=()
cd "$BACKUP_CONFIG_DIR"
for f in $BACKUP_CONFIG_FILES; do [ ! -e "$f" ] || files+=("$f"); done   # patterns are expanded here; missing ones are left out
[ "${#files[@]}" -gt 0 ] || { echo "none of BACKUP_CONFIG_FILES exists in $BACKUP_CONFIG_DIR" >&2; exit 1; }
log "settings (${#files[@]} files)"
tar -cf - "${files[@]}" | stream_to_restic "config" "config-$(backup_stamp).tar.age"
write_metric config
log "settings backup complete"
