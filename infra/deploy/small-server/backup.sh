#!/usr/bin/env bash
# Backups of the small server: every database, uploaded files, the engines' data and the settings, encrypted for a
# recovery key that is NOT on this server, every night. The work is done by infra/backup/*.sh (the same scripts as the
# larger set-ups); this file sets them up, runs them as one job and reports.
#   sudo infra/deploy/small-server/backup.sh setup     turn on (or change) the nightly backup and run the first one
#   sudo infra/deploy/small-server/backup.sh run       one backup now (what the timer calls)
#   sudo infra/deploy/small-server/backup.sh list      the backups that exist
#   sudo infra/deploy/small-server/backup.sh expire-timer   daily removal of update.sh's week-old copy (no setup needed;
#                                                      install.sh and update.sh call it)
#        infra/deploy/small-server/backup.sh status    one line on how fresh they are (health.sh shows it; exit 1 = bad)
# Settings, in infra/.env (README.md "Backups" walks through each one):
#   BACKUP_AGE_RECIPIENTS=age1...      public recovery key(s), comma separated. The private half stays with the owner.
#   BACKUP_S3_ENDPOINT, BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY_ID, BACKUP_S3_SECRET_ACCESS_KEY   any S3-compatible bucket
#   BACKUP_S3_PREFIX (default agora), BACKUP_S3_REGION (default auto), BACKUP_PING_URL (called after each good backup)
# Without the BACKUP_S3_* settings the backups stay on this server's own disk, and every report says so.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; INFRA="$(cd "$HERE/../.." && pwd)"
ETC=/etc/agora; STATE=/var/lib/agora-backup; LOCAL_REPO=/var/backups/agora-restic
ROLLBACK="${AGORA_ROLLBACK_DIR:-/var/lib/agora-rollback}"   # update.sh's copy for going back
SYS="${AGORA_SYSTEM_ROOT:-}"                                # empty on a server; a folder in the tests
PARTS="pg-agora pg-keycloak pg-chat pg-feed vol-agora_zulip-data vol-agora_minio-data vol-agora_caddy-data config"
die() { echo "$*" >&2; exit 1; }
as_root() { [ "$(id -u)" = 0 ] || die "run it with sudo"; }

setting() {  # setting <name>: from the environment, else infra/.env
  if [ -n "${!1:-}" ]; then printf '%s' "${!1}"; else sed -n "s/^$1=//p" "$INFRA/.env" 2>/dev/null | tail -1; fi
}
state() { sed -n "s/^$1=//p" "$STATE/state" 2>/dev/null; }
set_state() {  # set_state <name> <value>: readable by everyone (times and a short reason, nothing secret)
  local tmp; tmp="$(mktemp "$STATE/.state.XXXXXX")"
  { grep -v "^$1=" "$STATE/state" 2>/dev/null || true; echo "$1=$2"; } >"$tmp"; chmod 644 "$tmp"; mv "$tmp" "$STATE/state"
}

setup() {
  as_root
  local recipient r repo offbox=1 rnd missing="" t
  recipient="$(setting BACKUP_AGE_RECIPIENTS)"
  case "$recipient" in
    "") die "No recovery key set, so there are NO BACKUPS. On your own computer (not here) run: age-keygen -o agora-recovery.key
Then put the public line (age1...) into infra/.env as BACKUP_AGE_RECIPIENTS=age1... and run this again. See README.md, Backups." ;;
    *AGE-SECRET-KEY*) die "BACKUP_AGE_RECIPIENTS holds the PRIVATE recovery key. It must never be on this server: remove it from
infra/.env, make a new key pair (this one was exposed) and set the public line, which starts with age1." ;;
  esac
  for r in ${recipient//,/ }; do [[ "$r" =~ ^age1[0-9a-z]{58}$ ]] || die "not an age public key: $r"; done
  for t in restic age; do command -v "$t" >/dev/null || missing="$missing $t"; done
  if [ -n "$missing" ]; then
    echo "installing:$missing"
    # shellcheck disable=SC2086  # a list of package names
    { command -v apt-get >/dev/null && { DEBIAN_FRONTEND=noninteractive apt-get install -yq $missing >/dev/null 2>&1 \
      || { apt-get update -q >/dev/null && DEBIAN_FRONTEND=noninteractive apt-get install -yq $missing >/dev/null; }; }; } \
      || die "could not install$missing; install them by hand and run this again"
  fi
  mkdir -p "$ETC" "$STATE" /var/cache/agora-restic; chmod 700 "$ETC" /var/cache/agora-restic; chmod 755 "$STATE"

  local endpoint bucket key secret
  endpoint="$(setting BACKUP_S3_ENDPOINT)"; bucket="$(setting BACKUP_S3_BUCKET)"
  key="$(setting BACKUP_S3_ACCESS_KEY_ID)"; secret="$(setting BACKUP_S3_SECRET_ACCESS_KEY)"
  if [ -n "$endpoint$bucket$key$secret" ]; then
    { [ -n "$endpoint" ] && [ -n "$bucket" ] && [ -n "$key" ] && [ -n "$secret" ]; } \
      || die "set all four: BACKUP_S3_ENDPOINT, BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY_ID, BACKUP_S3_SECRET_ACCESS_KEY"
    case "$endpoint" in https://*|http://*) ;; *) endpoint="https://$endpoint" ;; esac
    local prefix; prefix="$(setting BACKUP_S3_PREFIX)"
    repo="s3:${endpoint%/}/$bucket/${prefix:-agora}"
  else
    repo="$LOCAL_REPO"; offbox=0; mkdir -p "$repo"; chmod 700 "$repo"
  fi

  umask 077
  rnd() { head -c 24 /dev/urandom | base64 | tr -d '/+='; }
  [ -s "$ETC/restic.pass" ] || rnd >"$ETC/restic.pass"
  [ -s "$ETC/pgpass" ] || echo "agora-db:5432:*:agora_backup:$(rnd)" >"$ETC/pgpass"
  # The bucket keeps 15 days of nightly copies, then 8 weekly and 3 monthly ones: a deleted account is gone from the
  # last backup after about 3 months. This server's own disk is small: 3 days and one older week.
  local keep="--keep-within 15d --keep-weekly 8 --keep-monthly 3"
  [ "$offbox" = 1 ] || keep="--keep-within 3d --keep-weekly 2"
  line() { printf '%s=%q\n' "$1" "$2"; }
  {
    echo "# Written by infra/deploy/small-server/backup.sh setup. Settings: infra/backup/backup.env.example."
    line RESTIC_REPOSITORY "$repo"; line RESTIC_PASSWORD_FILE "$ETC/restic.pass"; line RESTIC_CACHE_DIR /var/cache/agora-restic
    if [ "$offbox" = 1 ]; then
      line AWS_ACCESS_KEY_ID "$key"; line AWS_SECRET_ACCESS_KEY "$secret"
      r="$(setting BACKUP_S3_REGION)"; line AWS_DEFAULT_REGION "${r:-auto}"
    fi
    line AGE_RECIPIENTS "$recipient"
    line COMPOSE_FILE "$INFRA/docker-compose.yml"; line COMPOSE_PROJECT agora
    line AGORA_DB_NAME "$(setting AGORA_DB_NAME)"; line AGORA_KC_DB_NAME "$(setting KC_DB_NAME)"
    line AGORA_DB_BACKUP_USER agora_backup; line PGPASSFILE "$ETC/pgpass"
    line BACKUP_REQUIRED_SERVICES "zulip-db mastodon-db"
    line BACKUP_VOLUMES "agora_zulip-data agora_minio-data agora_caddy-data"
    line BACKUP_CONFIG_DIR "$INFRA"
    line BACKUP_CONFIG_FILES ".env env/*.env deploy/small-server/accounts.txt deploy/small-server/backup-manifest.txt"
    line BACKUP_HOST_TAG agora-small; line BACKUP_KEEP "$keep"; line METRICS_DIR "$STATE"
    line BACKUP_MAX_AGE_HOURS 26; line BACKUP_PING_URL "$(setting BACKUP_PING_URL)"; line BACKUP_OFF_BOX "$offbox"
    # Low memory: one thread at a time, and tidy up early.
    line GOMAXPROCS 1; line GOGC 25
  } >"$ETC/backup.env"
  {
    echo "# Agora recovery sheet. Keep it in your password manager, NOT only on this server and NOT next to the recovery key."
    echo "# Restoring needs this file and the recovery key (AGE-SECRET-KEY-1...): infra/deploy/small-server/README.md, Restore."
    line RESTIC_REPOSITORY "$repo"; line RESTIC_PASSWORD "$(cat "$ETC/restic.pass")"
    grep -E '^AWS_' "$ETC/backup.env" || true
    line AGE_RECIPIENTS "$recipient"
  } >"$ETC/recovery-sheet.env"
  umask 022

  if command -v systemctl >/dev/null && [ -d /run/systemd/system ]; then
    for t in service timer; do sed "s#@INFRA@#$INFRA#" "$HERE/systemd/agora-small-backup.$t" >"/etc/systemd/system/agora-small-backup.$t"; done
    systemctl daemon-reload; systemctl enable --now agora-small-backup.timer >/dev/null 2>&1
    echo "nightly backup on (02:10, systemd timer agora-small-backup). First backup now:"
    systemctl start agora-small-backup.service || { journalctl -u agora-small-backup -n 25 --no-pager -o cat; die "THE FIRST BACKUP FAILED (above)."; }
  else
    echo "no systemd here: run '$HERE/backup.sh run' every night from this machine's scheduler. First backup now:"
    "$HERE/backup.sh" run || die "THE FIRST BACKUP FAILED (above)."
  fi
  status || true
  echo
  echo "KEEP A COPY OFF THIS SERVER, now: sudo cat $ETC/recovery-sheet.env   (paste it into your password manager)"
  echo "Without that sheet and your recovery key nobody can restore these backups."
  [ "$offbox" = 1 ] || not_off_box
}
not_off_box() {
  echo "WARNING: BACKUPS ARE ONLY ON THIS SERVER'S OWN DISK. If the server is lost, they are lost with it."
  echo "         Set the four BACKUP_S3_* settings in infra/.env (README.md, Backups) and run: sudo $HERE/backup.sh setup"
}

# update.sh keeps a plain, unencrypted copy of the data for going back. It goes after a week whatever happens to the
# backups, so this is a small script of its own, outside the code (a return to an older version leaves it in place).
expire_script() {
  printf '#!/bin/sh\n# Written by Agora'"'"'s backup.sh: removes update.sh'"'"'s copy of the data once it is a week old.\n'
  printf "base='%s'\n" "$ROLLBACK"
  cat <<'EOF'
[ -d "$base/last" ] || exit 0
mark="$base/last/since"; [ -e "$mark" ] || mark="$base/last/volumes"; [ -e "$mark" ] || mark="$base/last"
[ -n "$(find "$mark" -maxdepth 0 -mtime +6)" ] || exit 0
exec 9>"$base/lock"; flock -n 9 || exit 0   # an update or a return is using it
rm -rf "$base/last"
EOF
}
expire_timer() {
  as_root
  local bin=/usr/local/sbin/agora-rollback-expire units="$SYS/etc/systemd/system"
  mkdir -p "$SYS/usr/local/sbin"; expire_script >"$SYS$bin"; chmod 755 "$SYS$bin"
  if command -v systemctl >/dev/null && [ -d "$SYS/run/systemd/system" ]; then
    mkdir -p "$units"
    printf '[Unit]\nDescription=Agora: remove the week-old copy kept by update.sh\n\n[Service]\nType=oneshot\nExecStart=%s\n' \
      "$bin" >"$units/agora-rollback-expire.service"
    printf '[Unit]\nDescription=Schedule: agora-rollback-expire, every day\n\n[Timer]\nOnCalendar=daily\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n' \
      >"$units/agora-rollback-expire.timer"
    systemctl daemon-reload && systemctl enable --now agora-rollback-expire.timer >/dev/null 2>&1
  elif [ -d "$SYS/etc/cron.daily" ]; then ln -sf "$bin" "$SYS/etc/cron.daily/agora-rollback-expire"
  else echo "no systemd and no cron here: run $bin every day from this machine's scheduler" >&2; return 1
  fi
}

load() { [ -r "$ETC/backup.env" ] || die "backups are not set up: sudo $HERE/backup.sh setup"; export BACKUP_ENV="$ETC/backup.env"
  set -a; . "$BACKUP_ENV"; set +a; }

run() {
  as_root
  expire_script | sh || echo "WARNING: could not remove update.sh's old copy in $ROLLBACK" >&2  # before anything can fail
  load
  # The nightly run waits for an update to end: half way through one the databases are stopped, or about to be put back.
  if [ -z "${AGORA_UPDATE_RUNNING:-}" ] && [ -e "$ROLLBACK/lock" ]; then
    exec 7>>"$ROLLBACK/lock"; flock -w 7200 7 || die "an update has been running for two hours: no backup now"; exec 7>&-
  fi
  exec 9>"$STATE/lock"; flock -n 9 || die "another backup is running"
  # Locks in the store left by a run that was killed (a restart in the night) would stop every later one. Only stale ones go.
  restic unlock >/dev/null 2>&1 || true
  local stamp failed="" part ids; stamp="$(date -u +%Y%m%dT%H%M%SZ)"; export BACKUP_STAMP="$stamp"
  for part in postgres volumes; do bash "$INFRA/backup/backup-$part.sh" || failed="$failed $part"; done
  if [ -z "$failed" ]; then
    { echo "backup $stamp"; echo "code $(cd "$INFRA/.." && git -c safe.directory='*' rev-parse HEAD 2>/dev/null || echo 'not a clone')"
      "$HERE/dc" config --images 2>/dev/null | sort -u; } >"$HERE/backup-manifest.txt"
    # Last on purpose: a backup counts as complete (restore.sh) once its settings part is there.
    bash "$INFRA/backup/backup-config.sh" || failed=" settings"
  fi
  if [ -n "$failed" ]; then
    # Drop the parts that did get stored, so that every backup in the list is whole.
    ids="$(runs --ids "$stamp" 2>/dev/null || true)"
    # shellcheck disable=SC2086  # a list of snapshot ids
    [ -z "$ids" ] || restic forget $ids >/dev/null 2>&1 || true
    set_state last_failure "$(date +%s)"; set_state failed_part "$(echo $failed)"
    die "BACKUP FAILED:$failed"
  fi
  set_state last_success "$(date +%s)"; set_state off_box "$BACKUP_OFF_BOX"; set_state failed_part ""
  # Tidying up is not the backup: its failure is reported, the backup stays good.
  set_state prune_failed ""
  PRUNE_SKIP_CHECK=1 bash "$INFRA/backup/backup-host/prune.sh" >/dev/null || set_state prune_failed "$(date +%s)"
  if [ "$(date +%u)" = 7 ]; then restic check --read-data-subset=5% >/dev/null || { set_state failed_part "weekly check"
    set_state last_failure "$(date +%s)"; die "THE STORED BACKUPS DID NOT PASS THE WEEKLY CHECK"; }; fi
  [ -z "${BACKUP_PING_URL:-}" ] || curl -fsS -m 20 -o /dev/null "$BACKUP_PING_URL" || echo "could not reach BACKUP_PING_URL" >&2
  echo "backup $stamp complete"
}

runs() {  # runs [--ids <stamp>]: complete backups, newest first ("<stamp> <parts missing or ok>"), or one backup's snapshot ids
  restic snapshots --json | python3 -c '
import json, re, sys
parts, want = sys.argv[1].split(), sys.argv[3] if len(sys.argv) > 3 else None
runs = {}
for s in json.load(sys.stdin) or []:
    m = re.search(r"-(\d{8}T\d{6}Z)\.", s["paths"][0])
    if m:
        runs.setdefault(m.group(1), {})[(s.get("tags") or [""])[0]] = s["id"]
if want:
    print(" ".join(runs.get(want, {}).values()))
else:
    for stamp in sorted(runs, reverse=True):
        missing = [p for p in parts if p not in runs[stamp]]
        print(stamp, "ok" if not missing else "INCOMPLETE, without " + ", ".join(missing))' "$PARTS" "$@"
}

status() {
  local ok now age bad=0; now="$(date +%s)"
  if [ ! -r "$STATE/state" ]; then echo "FAIL  backups: NOT SET UP, nothing is being backed up (README.md, Backups)"; return 1; fi
  ok="$(state last_success)"
  if [ -z "$ok" ]; then echo "FAIL  backups: none has ever succeeded"; bad=1
  else
    age=$(((now - ok) / 3600))
    if [ "$age" -ge 26 ]; then echo "FAIL  backups: the newest good one is $age hours old (they run every night)"; bad=1
    elif [ -n "$(state failed_part)" ]; then echo "FAIL  backups: the last run failed ($(state failed_part)); the newest good one is $age hours old"; bad=1
    else echo "ok    backups: newest is $age hours old, $([ "$(state off_box)" = 1 ] && echo 'stored off this server' || echo 'ON THIS SERVER ONLY')"; fi
  fi
  [ "$bad" = 0 ] || echo "      why: sudo journalctl -u agora-small-backup -n 40"
  [ "$(state off_box)" = 1 ] || echo "WARN  backups are only on this server's own disk: if the server is lost, they are lost too"
  [ -z "$(state prune_failed)" ] || echo "WARN  backups: old copies could not be removed on the last run"
  return "$bad"
}

case "${1:-}" in
  setup|run|status) "$1" ;;
  list) as_root; load; runs ;;
  expire-timer) expire_timer ;;
  *) sed -n '2,10p' "$0" | cut -c3-; exit 2 ;;
esac
