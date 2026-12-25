# Keys and erasure (Forgetful Referee)

Status: implemented and unit-tested (security lane 7). Code: `services/agora/core/crypto.py` (KeyService),
`services/agora/modules/referee/keys.py`, `erasure.py` (`erase`, `expire_due`), migration `e7a5c2d9f041`.

## The problem this fixes
Before: each referee session's AES key (`referee_sessions.session_key`) sat in the same database as the
ciphertext (`referee_secrets.ciphertext`). "Erasure" set both columns to NULL, but every database backup,
streaming replica, WAL archive or disk snapshot taken while the session was open kept **both**, so anyone holding
a backup could decrypt the secrets later. The key and the data shared one failure domain.

## Design: envelope encryption with keys outside the database
- Per session, a key is created in a **KeyService** that is not the app database; the DB stores only its id
  (`referee_sessions.key_ref`, not key material).
- Per secret, a fresh random 256-bit **data key (DEK)** encrypts the content with AES-256-GCM (AAD binds session and
  side). The DEK is stored only **wrapped** by the session key (`referee_secrets.wrapped_dek`, AAD-bound too).
- **Cryptographic erasure** (after the run, on cancel, on expiry, when a party is deleted, banned or blocked, when a group is archived): `KeyService.destroy(key_ref)`, then the ciphertext, nonce
  and wrapped DEK columns are cleared, `key_destroyed_at` is set, and the sealed erasure record
  (`referee.erasure/v3`) states the key service and `key_destroyed`. The record is sealed for one side, so it holds no hash
  of either secret.
- If the key service is unreachable at erase time the columns are still cleared, the record says
  `key_destroyed: false`, and the periodic job `referee.destroy_pending_keys` (every 15 min) retries.
- Nothing waits for ever: an unanswered proposal ends after 14 days, an agreed check after 7 (`AGORA_REFEREE_PROPOSAL_DAYS`,
  `AGORA_REFEREE_SECRET_DAYS`; job `referee.expire_due` every 15 min).
- If a database transaction rolls back after `destroy` succeeded, the row keeps unreadable ciphertext: fail closed. The next submission notices the
  missing key and closes the check.

Key services (`AGORA_KEY_SERVICE`):
| kind | where keys live | allowed in production |
|---|---|---|
| `memory` (default in dev/tests via `auto` without `AGORA_KEY_DIR`) | process memory, lost on restart | **no** (startup refused) |
| `local_file` (`AGORA_KEY_DIR`) | one 0600 file per key in a 0700 directory | yes, for self-hosting, if the directory is outside the DB, its backups and its volume snapshots |
| `vault_transit` (`AGORA_VAULT_ADDR`, `AGORA_VAULT_TOKEN`, `AGORA_VAULT_TRANSIT_MOUNT`) | HashiCorp Vault / OpenBao transit; one non-exportable key per session, `derived=true` with the AAD as context | yes (recommended) |

Production startup (`Settings.problems` -> `create_app` and the worker) refuses `memory`, `local_file` without a
directory, and `vault_transit` without address and token. A cloud KMS fits the same interface
(`create_key/wrap/unwrap/destroy`); not built.

## What erasure guarantees
After `erase` with `key_destroyed: true`:
1. The live database no longer holds the ciphertext, nonce or wrapped DEK of either secret.
2. Every **copy of the database made at any time** (backups, PITR base backups, WAL archives, logical dumps,
   replicas, volume snapshots of the DB host) contains at most ciphertext + wrapped DEK + key id. Without the
   destroyed session key these are computationally useless (AES-256-GCM). Tested:
   `test_saved_copy_of_ciphertext_is_unreadable_after_erasure`, `test_database_alone_cannot_decrypt`.
3. What remains: the two SHA-256 hashes (sealed), the answers, the audit trail and the sealed erasure record.
   A hash can confirm a guess of the exact secret text; it does not reveal it.

## What erasure does NOT guarantee (document to users and operators)
- **Key-service backups.** If the KeyService itself is backed up (Vault storage snapshots, a backup of
  `AGORA_KEY_DIR`), a key destroyed today can be restored from an older key backup and, together with an old DB
  backup, decrypt. Erasure is only as final as the key service's own retention. Operators must either not back up
  per-record keys (they are short-lived by design: a referee session lives minutes to days) or keep key backups on a
  short, documented retention (recommendation: at most 7 days) that is **strictly separate** from DB backups
  (different storage, credentials and people). See NEEDS_HUMAN.
- **The window before erasure.** While a session is open, anyone with both the DB and the key service (or the API
  host's memory) can decrypt. The API process holds plaintext in memory during submission and the run.
- **Plaintext outside these columns.** The run itself: with the `local`/`hosted` runner the API host (or the hosted
  LLM provider) sees plaintext; with the `ground` runner the Neutral Ground host stages it in a per-job directory
  that is unlinked (not securely overwritten) after the job. Swap, core dumps, kernel page cache and crash reports
  on those hosts are out of scope. Request bodies must not be logged by any proxy in front of the API.
- **File overwrite on SSD / copy-on-write filesystems.** `LocalFileKeyService.destroy` overwrites the key file once,
  fsyncs and unlinks it. On SSDs (wear levelling), ZFS/btrfs or snapshotting volumes, old blocks can survive. Put
  `AGORA_KEY_DIR` on an encrypted volume that is not snapshotted, or use Vault.
- **Vault semantics.** Deleting a transit key removes it from Vault's storage; Vault storage backups and
  performance/DR replicas taken before the delete still contain it until their own retention expires.
- **Legacy rows.** Sessions approved before migration `e7a5c2d9f041` keep their key in `session_key` (in the DB).
  They still work and the key column is cleared on erase, but their old backups stay decryptable. Such sessions
  are short-lived; none should remain open after deploy + the longest session lifetime.
- **The hashes and answers are kept on purpose.** They are not erased.

## Operator checklist
- Set `AGORA_KEY_SERVICE=vault_transit` (or `local_file` with `AGORA_KEY_DIR` on a separate, non-snapshotted,
  encrypted volume). Exclude the key store from DB backup jobs and vice versa.
- Give the API a Vault token limited to `transit/keys/agora-*` create/config/delete and `transit/encrypt|decrypt/agora-*`.
- Monitor `referee_sessions` rows with `erased_at` set and `key_destroyed_at` NULL (pending key destruction).
- Document DB backup retention, WAL archive retention, replica lag and key-service backup retention in the
  privacy policy: erasure is final once the key-service retention has passed.
