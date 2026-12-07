#!/usr/bin/env bash
# Test server only (third-pass audit N19: "the test server has none"): turn on the nightly encrypted backups with the
# same scripts and systemd timers as production (infra/backup/), run the first backup now, and prove a restore.
# Idempotent: re-running keeps existing keys and passwords. Run as root on the VM:
#   sudo infra/deploy/test-server/backup-setup.sh age1<public key>            (recommended: identity made OFF the VM)
#   sudo infra/deploy/test-server/backup-setup.sh --generate-key              (test only: makes the identity here)
# Repository: BACKUP_REPO (default /var/backups/agora-restic, a local folder: protects against mistakes and database
# damage, NOT against losing the VM). For off-VM copies set BACKUP_REPO to a restic URL, e.g. gs:<bucket>:/agora with
# the VM's service account (docs/NEEDS_HUMAN.md), or rest:https://... for an append-only rest-server.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; INFRA="$(cd "$HERE/../.." && pwd)"
[ "$(id -u)" = 0 ] || { echo "run as root (sudo)" >&2; exit 2; }
arg="${1:?age public key (age1...) or --generate-key}"
for t in docker restic age age-keygen; do
  command -v "$t" >/dev/null || { echo "missing $t: apt-get install -y restic age" >&2; exit 2; }
done
etc=/etc/agora; mkdir -p "$etc"; chmod 700 "$etc"
repo="${BACKUP_REPO:-/var/backups/agora-restic}"
case "$repo" in /*) mkdir -p "$repo"; chmod 700 "$repo" ;; esac

if [ "$arg" = "--generate-key" ]; then
  key=/root/agora-backup-identity.key
  [ -s "$key" ] || age-keygen -o "$key" 2>/dev/null
  chmod 600 "$key"
  recipient="$(age-keygen -y "$key")"
  echo "WARN: the backup identity is $key ON THIS VM. Copy it off (two places), then delete it here:"
  echo "      a stolen VM must not be able to decrypt its own backups."
else
  case "$arg" in age1*) recipient="$arg" ;; *) echo "not an age public key: $arg" >&2; exit 2 ;; esac
fi

rnd() { head -c 24 /dev/urandom | base64 | tr -d '/+='; }
[ -s "$etc/restic.pass" ] || { rnd >"$etc/restic.pass"; echo "new restic password in $etc/restic.pass (keep a copy off the VM)"; }
[ -s "$etc/pgpass" ] || echo "agora-db:5432:*:agora_backup:$(rnd)" >"$etc/pgpass"
chmod 600 "$etc/restic.pass" "$etc/pgpass"
envv() { sed -n "s/^$1=//p" "$INFRA/.env"; }
cat >"$etc/backup.env" <<EOF
# Written by infra/deploy/test-server/backup-setup.sh. See infra/backup/backup.env.example for each setting.
RESTIC_REPOSITORY=$repo
RESTIC_PASSWORD_FILE=$etc/restic.pass
AGE_RECIPIENTS=$recipient
COMPOSE_FILE=$INFRA/docker-compose.yml
COMPOSE_PROJECT=agora
AGORA_DB_NAME=$(envv AGORA_DB_NAME)
AGORA_DB_BACKUP_USER=agora_backup
AGORA_KC_DB_NAME=$(envv KC_DB_NAME)
PGPASSFILE=$etc/pgpass
BACKUP_HOST_TAG=agora-test
BACKUP_VOLUMES="agora_zulip-data agora_minio-data agora_caddy-data"
METRICS_DIR=/var/lib/node_exporter/textfile
BACKUP_MAX_AGE_HOURS=26
DRILL_PG_IMAGE=pgvector/pgvector:pg16
EOF
chmod 600 "$etc/backup.env"

# The units call /opt/agora/infra/backup/*.sh; on the test server the checkout lives there already.
[ "$INFRA" = /opt/agora/infra ] || echo "WARN: units expect /opt/agora/infra/backup (this checkout is $INFRA)"
install -m 0644 "$INFRA"/backup/systemd/*.service "$INFRA"/backup/systemd/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now agora-backup-postgres.timer agora-backup-volumes.timer agora-backup-check.timer

echo "== first backup (creates the repository and the backup role)"
systemctl start agora-backup-postgres.service
systemctl start agora-backup-volumes.service
(set -a; . "$etc/backup.env"; set +a; restic snapshots --compact | tail -n 8)
echo "== restore proof on a throw-away database (does not touch the real one)"
if [ -n "${SELFTEST_SKIP:-}" ]; then echo "skipped (SELFTEST_SKIP)"; else
  env -u BACKUP_ENV bash "$INFRA/backup/selftest.sh"; fi
if [ "$arg" = "--generate-key" ]; then
  echo "== restore drill of the REAL newest backup (identity still on this VM)"
  BACKUP_ENV="$etc/backup.env" AGE_IDENTITY_FILE="$key" bash "$INFRA/backup/restore-drill.sh"
else
  echo "Run the restore drill of the real backup where the identity is: AGE_IDENTITY_FILE=... infra/backup/restore-drill.sh"
fi
systemctl list-timers 'agora-backup-*' --no-pager
