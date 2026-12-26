# Backup and restore

Status: 2026-12-25. Sections 1 to 7 are the design for a set-up with a separate backup host. The scripts have run against
throw-away databases (`infra/backup/selftest.sh`) and, for the small server, against real engines on a test machine;
none has run on a production server or against the remote store it will use. Files: `infra/backup/` (scripts,
`systemd/`, `backup-host/`), `infra/postgres/roles.sql` (role `agora_backup`).

**The small server** (one host, `infra/deploy/small-server/`) uses the same scripts with its own set-up, schedule and
restore: [its README](../../infra/deploy/small-server/README.md) ("Backups", "Restore") is the guide there. Where it
differs from the design below:
- The store is an S3-compatible bucket (or, until one is set, the server's own disk). The server can delete from it;
  the bucket's lock rules in the README limit that.
- The settings, `infra/.env` and `infra/env/*.env` included, are backed up, age-encrypted like the data, because a
  restore needs their secrets (`AGORA_SEAL_SERVER_KEY` among them).
- Kept: every night for 15 days, then 8 weekly and 3 monthly copies.
- `update.sh` also keeps one unencrypted copy on the server for going back, removed after a week.

## 1. Threat being designed against
A compromised production host (or a malicious admin there) must not be able to (a) delete or corrupt the backups,
(b) read the backups, or (c) learn where the offline keys are. Ransomware that encrypts the app host and then deletes
the backups is the standard failure; so is a stolen backup that decrypts with a key sitting next to it.

## 2. Design
| Concern | Design |
|---|---|
| Tool | restic over a REST repository (`rest-server --append-only --private-repos`) on a **separate backup host in a separate provider account**. The alternative with the same property is an S3-compatible bucket with Object Lock (compliance mode, at least 35 days) and a write-only credential. |
| Can't delete | The production host holds the *writer* credential: it can add data and snapshots, not remove or overwrite them. `restic forget --prune` runs on the backup host through a second rest-server instance (`127.0.0.1:8001`, same user name, different password) reachable only over the management network, by a human admin (`backup-host/prune.sh`). |
| Can't read | Every stream is **age-encrypted to offline recipients before restic sees it** (`stream_to_restic` in `lib.sh`; the script refuses to run without `AGE_RECIPIENTS`). restic's own repository key necessarily sits on the production host; the age private identities do not. Two recipients (two custodians, two removable media, different locations), plus the secret manager entry for the restic passphrase. |
| Keys off-host | age identities: offline only. restic passphrase: on the production host (needed to write) and in the secret store. rest-server credentials: writer on the production host, admin on the admin's workstation. No key needed to *restore* lives on any internet-connected production machine. |
| What is backed up | Postgres: Agora app DB, Keycloak DB (same server), chat engine DB, feed engine DB (`pg_dump -Fc`, custom format, piped, never written to disk on the host). Volumes: chat engine data, MinIO objects, Caddy state (`tar` stream). Not backed up on purpose: Redis (rebuildable), the key service store (`AGORA_KEY_DIR`/Vault; see section 6), `.env` (belongs in the secret manager, RUNBOOK; the small server backs it up encrypted, above). |
| DB identity | `agora_backup` (roles.sql): `pg_read_all_data`, 2 connections, no write. Password from a 0600 file on the host. |
| Schedule | systemd timers: Postgres 02:10 daily, volumes 03:10 daily, `restic check --read-data-subset=5%` Sunday 05:00; `OnFailure` writes a failure metric. Success writes `agora_backup_last_success_timestamp_seconds{job=...}` for the node_exporter textfile collector. Alerts: `BackupTooOld` (>26 h), `BackupMetricMissing`, `BackupJobFailed`, `RestoreDrillOverdue` (`infra/monitoring/prometheus/alerts/agora.rules.yml`). |
| Restore drill | `infra/backup/restore-drill.sh`: fetch newest Agora dump, decrypt with the offline identity, `pg_restore` into a scratch pgvector container on an internal Docker network with RAM-backed storage, run checks (at least 100 tables, `alembic_version` present, `users` and `event_outbox` readable, payments ledger sums to zero per transaction and currency, no legacy referee key material after erasure, pgvector works), delete everything, print the elapsed time. |

Why the drill is human-run: decrypting needs the offline identity, which by design is not on a server. An unattended
drill would need a decrypting key on a machine, defeating "can't read". The automated parts are the integrity check
and the freshness alerts.

Cost of the design, stated plainly: age output is incompressible and non-deduplicable, so restic deduplication does not
help; every night stores a full dump. Fine for a small database. For large MinIO data, replace the volume archive with
bucket replication to a second object-lock bucket (versioned, write-only identity) instead of tar streams.

## 3. RPO and RTO proposals (to be confirmed by the owner; measure in the drill)
| | Proposal | How it is met |
|---|---|---|
| RPO, Agora DB | 24 h now; **15 min** once WAL archiving is added | nightly dump now. For 15 min: `archive_command` shipping WAL, encrypted the same way, to the same append-only repo (not built; needs the production host and a decision on pgBackRest vs `wal-g`) |
| RPO, chat/feed DBs and files | 24 h | nightly |
| RTO, restore of the Agora DB on a prepared host | 4 h | measured by the drill (it prints the elapsed time); record each result below |
| RTO, full stack on a new host | 24 h | needs infrastructure as code for hosts (TARGET_ARCHITECTURE phase 3) |
Drill results table (to be filled by the operator): date, snapshot, elapsed seconds, checks passed, who ran it.

## 4. Retention
`backup-host/prune.sh`: keep 14 daily, 8 weekly, 3 monthly snapshots per tag (so the oldest data is about 3 months
old). Object Lock minimum 35 days when the bucket variant is used. This must match the deletion promise in the privacy
policy: **a deleted account can survive in a backup for up to the longest retention (about 3 months)**; say so
(NEEDS_HUMAN, lawyer). Shorter monthly retention shortens that exposure; longer improves ransomware recovery. Proposal
to review: drop the monthly tier to 1 if the lawyer wants 60 days.

## 5. Restore procedure (outline, to be rehearsed)
1. Custodian brings the age identity (offline medium) to a clean machine with no browser sessions; never a staff laptop with other data.
2. `AGE_IDENTITY_FILE=... infra/backup/restore-drill.sh` first, to prove the snapshot restores.
3. For a real restore: `restic dump latest --tag pg-agora /<file>.dump.age | age -d -i <identity> | pg_restore -d <new db> --no-owner`, then
   run `infra/postgres/roles.sql`, then `alembic upgrade head`, then start services with the kill switches `agents`,
   `execution`, `exports`, `payments` on until reconciliation (INCIDENT_PLAYBOOK).
4. Rotate every secret that was on the lost host (CREDENTIALS.md order) before reopening.
5. Re-apply cryptographic erasure (section 6) before reopening.
6. Note the incident in the security event store.

## 6. Interaction with cryptographic erasure ([KEYS_AND_ERASURE.md](KEYS_AND_ERASURE.md))
- DB dumps hold ciphertext + wrapped DEK + key id for referee secrets, never key material (for sessions after
  migration `e7a5c2d9f041`). A restored dump therefore cannot decrypt a session whose key was destroyed. **That
  property holds only if per-record keys are not in any backup with a longer life than the data.** So: the key
  service store is excluded from `backup-volumes.sh` (`BACKUP_VOLUMES` lists only chat data, MinIO, Caddy), and if an
  operator backs the key store up at all it must be a separate repository, credentials and custodians, with at most 7
  days retention.
- After restoring an old DB dump, sessions that were erased after the dump was taken reappear as unerased rows whose
  keys are gone: they stay unreadable (fail closed). Rows whose erasure happened *before* the dump are already scrubbed.
- General user deletion (`DELETE /account/me`) is **not** cryptographic for most modules: a restored backup brings
  deleted users back. Procedure after any restore: replay the deletion log (security event store records `user.deleted`
  ids; keep that list separate from the backup) before reopening to users. Needs a small replay tool (not built).
- The same retention window applies to the Vault/Seal key (`AGORA_SEAL_SERVER_KEY`): rotating it does not unseal old
  backups for an attacker who has the old key; do not store it in the backups (the small server is the exception above:
  its settings backup holds it, readable only with the offline recovery key).

## 7. Drill schedule
Monthly human-run restore drill (first Tuesday); additionally after any change to the scripts, the Postgres major
version, the schema's table count (update the "at least 100 tables" check), or custodian changes. Quarterly: a full
restore on a new host from nothing but the offline media and the secret store, timed. Yearly: rotate age recipients
(re-encrypt not needed for old snapshots; add the new recipient first, retire the old one only after the oldest
snapshot encrypted to it has expired). Weekly (automated): `restic-check.sh`.

## 8. Unverified / needs a human
Everything above was written without a server. Specific unknowns: restic `dump` path handling for `--stdin-filename`
snapshots, `docker compose exec -T` behaviour with the project name, the rest-server flags in the pinned version
(image tag is a placeholder, digest TODO), whether `pg_dump` under `pg_read_all_data` captures Keycloak's database
without extra grants, MinIO consistency while archived with `tar`. Provision the backup host and bucket, generate the
age keys with two custodians, and run the first drill: see NEEDS_HUMAN.

## First run and self-test (third-pass audit N19, 2026-12-07)
Reproduced on the build machine against a throw-away `agora-db` with the real schema: the first run failed three ways
(`role "agora_backup" does not exist`, because roles.sql is never applied; restic "cannot read both password and data
from stdin", because backup.env was sourced but not exported outside systemd; no repository yet). A fourth bug sat
behind them: roles.sql made `agora_backup` NOINHERIT, so even with the role pg_dump got "permission denied for table
alembic_version". And the restore drill could not run (`docker cp` into a read-only container; a readiness race).
Fixed: `ensure_repo` (init on restic exit 10 only), `ensure_backup_role` (idempotent, as the bootstrap superuser over
the container socket, password over stdin), exported env, `GRANT pg_read_all_data ... WITH INHERIT TRUE`, the drill
streams the dump in and also restores the Keycloak dump. `infra/backup/selftest.sh` repeats all of it and passed;
before the fix it failed at the first backup. Not run on a real server or a remote (rest-server, GCS) repository.
