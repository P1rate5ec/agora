#!/usr/bin/env bash
# Access logs are kept 14 days at most (docs/security/STAFF_ACCESS.md section 3). Caddy does that itself while it runs
# (daily roll, rolled files deleted after 12 days: infra/caddy/Caddyfile). This daily job covers what Caddy leaves:
#   - rolled files named by an older Caddy, which the current one does not recognise and never deletes;
#   - a live file nobody rolls because Caddy is stopped, or was restarted and has had no visitor since.
# Usage (root, from systemd/agora-log-cleanup.timer):
#   log-cleanup.sh            the logs folder of the Docker volume ${CADDY_VOLUME:-agora_caddy-data}
#   log-cleanup.sh <folder>   that folder (tests, other layouts)
# Only regular files called access*.log or access*.log.gz directly inside a folder called "logs" are ever touched:
# links are not followed, subfolders are not entered, and anything unexpected stops the job with an error.
# Ages: a file is deleted 12 days after its last line. With at most a day of lines per file and a day between runs,
# no line gets older than 14 days.
set -euo pipefail
export LC_ALL=C
KEEP_MINUTES=$((12 * 24 * 60))
IDLE_MINUTES=$((2 * 24 * 60))
stop() { echo "log-cleanup: $*" >&2; exit 1; }

if [ $# -gt 1 ]; then stop "usage: log-cleanup.sh [folder]"; fi
if [ $# = 1 ]; then dir="$1"; else
  volume="${CADDY_VOLUME:-agora_caddy-data}"
  root="$(docker volume inspect -f '{{ .Mountpoint }}' "$volume")" || stop "no Docker volume $volume"
  [ -n "$root" ] || stop "Docker volume $volume has no folder"
  dir="$root/logs"
  [ -e "$dir" ] || { echo "log-cleanup: no logs yet"; exit 0; }
fi
case "$dir" in /*) ;; *) stop "not an absolute path: $dir" ;; esac
[ ! -L "$dir" ] || stop "a link, not a folder: $dir"
[ -d "$dir" ] || stop "not a folder: $dir"
[ "$(basename "$(realpath -e -- "$dir")")" = logs ] || stop "not a folder called logs: $dir"
cd -P -- "$dir"

# The live file, untouched for two days: set aside under its own date, so new lines start a new file and this one ages
# out below. mv keeps the date of its last line, and nothing is lost if Caddy still has it open.
if [ ! -L access.log ] && [ -n "$(find . -maxdepth 1 -name access.log -type f -size +0 -mmin +$IDLE_MINUTES)" ]; then
  aside="access-idle-$(date -u -r access.log +%Y%m%dT%H%M%S).log"
  mv -n -- access.log "$aside"
fi
deleted="$(find . -maxdepth 1 -xdev -type f \( -name 'access*.log' -o -name 'access*.log.gz' \) ! -name access.log \
  -mmin +$KEEP_MINUTES -print -delete | wc -l)"
echo "log-cleanup: deleted $deleted file(s)"
