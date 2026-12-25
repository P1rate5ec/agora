#!/usr/bin/env bash
# Shared helpers for the Agora backup scripts. Source it; do not execute. UNTESTED against real servers.
set -euo pipefail
umask 077

: "${BACKUP_ENV:=/etc/agora/backup.env}"
# Exported (set -a): restic reads RESTIC_REPOSITORY / RESTIC_PASSWORD_FILE from the environment. Under systemd the
# EnvironmentFile= already exports them, but a manual or cron run only sourced them, and restic then stopped with
# "cannot read both password and data from stdin" (reproduced 2026-12-07, third-pass audit N19).
if [ -r "$BACKUP_ENV" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$BACKUP_ENV"
  set +a
fi

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing tool: $1" >&2; exit 2; }; }
require_var() { [ -n "${!1:-}" ] || { echo "missing setting: $1 (see backup.env.example)" >&2; exit 2; }; }

log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }

# age recipient flags from AGE_RECIPIENTS (comma separated). Refuses to run without a recipient: an unencrypted
# stream must never reach the repository.
age_args() {
  require_var AGE_RECIPIENTS
  local r out=()
  IFS=',' read -r -a recips <<<"$AGE_RECIPIENTS"
  for r in "${recips[@]}"; do
    case "$r" in age1*) out+=(-r "$r") ;; *) echo "bad age recipient (must start with age1)" >&2; exit 2 ;; esac
  done
  printf '%s\n' "${out[@]}"
}

# stream_to_restic <tag> <filename>: stdin -> age -> restic --stdin (restic adds its own encryption).
stream_to_restic() {
  local tag="$1" name="$2" list a args=()
  list="$(age_args)" || exit 2
  while IFS= read -r a; do args+=("$a"); done <<<"$list"
  age "${args[@]}" | restic backup --stdin --stdin-filename "$name" --tag "$tag" --host "${BACKUP_HOST_TAG:-agora-prod}"
}

# ensure_repo: the first run on a new repository must not fail. A repository that does not exist yet is initialised
# (an append-only rest-server accepts init: it only adds files). restic >= 0.17 says so with exit code 10; older
# releases (0.16.x, what Ubuntu 24.04 packages) exit 1 for every error, so there the message is read instead
# ("Is there a repository at the following location?"). Any other error (wrong password, unreachable host) stops the
# job: a wrong password must never be answered by creating a second repository.
ensure_repo() {
  local rc=0 err
  err="$(LC_ALL=C restic cat config 2>&1 >/dev/null)" || rc=$?
  if [ "$rc" = 0 ]; then return 0; fi
  if [ "$rc" = 10 ] || { [ "$rc" = 1 ] && grep -qF "Is there a repository at the following location?" <<<"$err"; }; then
    log "restic repository does not exist yet: initialising"; restic init >/dev/null
    return 0
  fi
  echo "restic repository not usable (restic exit $rc; check RESTIC_REPOSITORY / RESTIC_PASSWORD_FILE)" >&2; exit 1
}

# write_metric <job> : records the success time for Prometheus (alert BackupTooOld, threshold 26h).
write_metric() {
  local job="$1"
  [ -n "${METRICS_DIR:-}" ] || return 0
  mkdir -p "$METRICS_DIR"
  local tmp; tmp="$(mktemp "$METRICS_DIR/.agora_backup_${job}.XXXXXX")"
  {
    echo "# TYPE agora_backup_last_success_timestamp_seconds gauge"
    echo "agora_backup_last_success_timestamp_seconds{job=\"$job\"} $(date +%s)"
  } >"$tmp"
  chmod 0644 "$tmp"
  mv "$tmp" "$METRICS_DIR/agora_backup_${job}.prom"
}

# One stamp per backup job. A caller that runs several scripts as one job exports BACKUP_STAMP first: every file of the
# job then carries the same stamp in its name, which is how a restore finds the parts that belong together.
backup_stamp() { printf '%s' "${BACKUP_STAMP:-$(date -u +%Y%m%dT%H%M%SZ)}"; }

dc() { docker compose -p "${COMPOSE_PROJECT:-agora}" -f "${COMPOSE_FILE:?}" "$@"; }
