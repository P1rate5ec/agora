# seal: the sealing service

Shared building block (spec: "Trust between groups"). Seal something = fingerprint it (SHA-256), optionally
store it encrypted, timestamp it, and release it only when agreed conditions are met. Used by vault,
ipregistry, escrow, Race Radar, Forgetful Referee, Traveling Analysis, Neutral Ground.

A seal is evidence that content with a given hash existed no later than a time. It is **not** a patent,
copyright registration or legal advice; every proof bundle carries that statement.

## Three ways to seal
- **Hash-only** (`seal_hash`, `POST /v1/seal/hash`): the device hashes; the content never reaches the server.
- **Blinded hash** (`commit_alg: "hmac-sha256-salted/v1"`): the public value is
  `HMAC-SHA256(salt, "agora-seal/v2|commit|" + sha256(content) bytes)` with a random 32-byte salt made on the device, so a
  short or guessable content ("yes", a price, a name) cannot be found by trying values against the public chain. The salt
  is the *secret code* of the proof file. The member may let Agora keep a copy (`salt`, stored encrypted) or keep it alone;
  without it the seal can never be proven.
- **Payload** (`seal_payload`, `POST /v1/seal/payload`): the server keeps the bytes encrypted with **server-side envelope
  encryption, which is NOT end-to-end**: AES-256-GCM with a random per-seal key (AAD `agora-seal/v1|<seal_id>`), wrapped
  under the server key (AAD `agora-seal-key/v1|<seal_id>`). Seals made on the member route are blinded as well.

### Server key
`AGORA_SEAL_SERVER_KEY` (base64 of 32 bytes), label `AGORA_SEAL_SERVER_KEY_VERSION` (default `v1`). Without it a development
key is derived; production refuses to store content or codes under that key (503) instead of pretending. Rotation: set
the new key + a new label, list the old one in `AGORA_SEAL_SERVER_KEYS_OLD="v1=<base64>"`, call `api.rewrap_keys(db)` until it
returns 0. Keep old keys listed for as long as proofs signed under them must be recognised.
The same key derives the Ed25519 key (`signing.py`) that signs chain entries in proof files; public keys: `GET /seal/keys`.

## Timestamping (`timestamping.py`)
- `local_chain` (always on): append-only `seal_chain`; `entry_hash = sha256("agora-seal-chain/v1|{seq}|{prev_hash}|{sha256}|
  {seal_id}|{at}")`, genesis prev = 64 zeros. Appends take a Postgres advisory lock, so concurrent seals queue and never
  fork or fail. `verify_chain(db)` recomputes everything and also counts seals whose row no longer matches their entry.
- `rfc3161` (off unless `AGORA_SEAL_TSA_URL`): the answer is accepted only after checking status, imprint, nonce, time, message
  digest, signature and that the certificate is a timestamping one (`rfc3161.py`). `trusted` is true only with a chain to
  `AGORA_SEAL_TSA_CA_FILE`; otherwise the proof says the authority was not checked.
- `opentimestamps` (off unless `AGORA_SEAL_OTS_CALENDARS`): the calendar gets `sha256(value + 16 random bytes)`, never the
  sealed value. Its first reply is only a promise. The upgrade asks for the commitment *inside* that reply, at the calendar
  the reply names if that is one of the standard ones (otherwise at the configured one). `complete` only when a Bitcoin
  attestation is parsed (`ots.py`, strict: nothing the standard client would refuse), exported as a normal `.ots` file.
  Agora does not look up the block; the proof gives height and expected merkle root for anyone to compare.
- `sandbox` (`AGORA_SEAL_SANDBOX_TIMESTAMP=1`, never in production): a labelled TEST timestamp; proofs carrying one (or one that came
  through an injected transport) say `"sandbox": true`.
- Sealing never waits for the network: outside stamps are fetched by an after-commit side effect and retried by the job.
  The real transport is used only with `AGORA_SEAL_TIMESTAMP_NETWORK=true`.
- Job (hourly, `seal.upgrade_pending_proofs` in `agora/jobs.py`, run by the jobs worker): `api.upgrade_pending_proofs(db)` retries outside stamps fairly and runs due release rules.

## Release policies (`policy.py`)
- `{"type": "all_of" | "k_of_n", "approvers": [ids], "k": int, "not_before": iso | None, "recipients": [ids]}`; no approvers +
  `not_before` = a date rule. `{"type": "inactivity", "inactive_days": 14..3650, "recipients": [ids]}` = check-in rule: the
  owner is warned 7 days before and it never opens less than 3 days after a warning, however long the server was off; it
  never opens because the owner was banned or paused.
- No policy = never released (the owner can always read their own content). Release is final and announced once.
- An approver whose account is deleted becomes a placeholder: the rule stays as strict, and the owner may name a
  replacement for someone who is gone, never for someone who can still approve.
- Recipients are not told a seal exists before it opens. Approvers see title, owner and rule, never the note or the code;
  the sealed value, its chain link, `verify` and the proof file only once it is open (a plain hash can be guessed).
- Seals of other modules (`origin="system"`) are listed for their owner, but approved, opened and erased only by that module.
Events: `seal.created` {seal_id, owner_id, kind, sha256}, `seal.released` {seal_id, owner_id, kind} (once).

## api.py
- `seal_payload(db, owner_id, payload: bytes, kind, meta=None, store_ciphertext=False, release_policy=None) -> dict`
- `seal_hash(db, owner_id, sha256_hex, kind, meta=None, release_policy=None, commit_alg="sha256", salt=None) -> dict` (ValueError on
  bad hash/policy). For short or guessable content: `seal_hash(..., salted_commitment(sha, salt), ..., commit_alg=COMMIT_SALTED, salt=salt)`
- `get_seal(db, seal_id) -> dict | None`
- `verify_payload(db, seal_id, payload: bytes) -> bool`, `verify_hash(db, seal_id, sha256_hex) -> bool`
- `approve_release(db, seal_id, user_id) -> dict` (LookupError if missing, PermissionError if not an approver)
- `is_released(db, seal_id) -> bool`
- `release_payload(db, seal_id) -> bytes | None` (plaintext once released; caller checks who may receive it)
- `owner_payload(db, seal_id, user_id) -> bytes | None`
- `proof_bundle(db, seal_id) -> dict | None`; `verify_bundle(bundle, content=None, sha256_hex=None, public_keys=None) -> {"ok",
  "made_by_agora", "checks"}` (`ok` = the numbers fit; only `made_by_agora: true` says who made it, and needs the keys)
- `verify_chain(db) -> {"ok", "length", "head", "broken_at"}`; `upgrade_pending_proofs(db, limit=200) -> int`
- `export_user_data(db, user_id) -> dict`; `delete_user_data(db, user_id) -> int`
- `on_switched_on(db, off_since, now)`: called by the worker when seals are switched on after a pause: it counts as a
  check-in, so no check-in rule opens because its owner could not reach the page.

Seal dict: `seal_id, owner_id, kind, sha256, meta, created_at, release_policy, approvals, released, released_at,
has_ciphertext, timestamp {at, methods {method: status}, chain_seq, chain_entry_hash}`.

- `rewrap_keys(db, limit=500) -> int` (after a key rotation)

## Routes (under /v1)
- `POST /seal/hash` {sha256, commit_alg?, salt?, title, note, kind, release_policy}; `POST /seal/payload` {payload_b64, ...} (human)
- `GET /seal/mine?limit&offset`; `GET /seal/shared` waiting for my approval or opened to me
- `GET /seal/keys` signing keys; `GET /seal/chain` newest link; `GET /seal/chain/verify` full check (staff)
- `GET /seal/{id}` owner, approver, or recipient once open (others 404); `DELETE /seal/{id}` erase (owner)
- `POST|DELETE /seal/{id}/approve` approve / take back while closed (human approver)
- `POST /seal/{id}/approvers/replace` {old_user_id, new_user_id}; `POST /seal/{id}/check-in`
- `POST /seal/{id}/verify` {sha256} -> {matches}; `GET /seal/{id}/proof` proof file; `GET /seal/{id}/payload` content (base64)
- `POST /seal/verify-bundle` {bundle, sha256?} `ok` only when signed by Agora's key or found in its chain; + `made_by_agora`, `in_agora_chain`

## Offline verification
`python verify.py proof.json <file-or-sha256> [agora-public-key-hex]` needs only the Python standard library. It checks the
content (through the blinding), the chain entry, Agora's signature and the path of the OpenTimestamps proof to its block.
Exit code 0 needs Agora's key; without it a file that fits together ends with 3, because anybody could have made and dated
it. An unsigned file fails. Who signed an RFC 3161 token is for `openssl ts -verify`, the block itself for `ots verify`.

## Deletion and export
Erasing (or deleting the account) removes content, keys, code, title, note and rule; the sealed value and its chain entry
stay because the chain is append-only, no longer linked to a person. Export covers own seals and seals naming the member.
Events consumed: `user.deleted` {user_id}.

## Known limits
A server operator could rebuild the whole chain and re-sign it; only an outside timestamp (or a member's saved chain
head / proof file) protects against that. With outside timestamps on, every seal gets its own; the chain head itself is not
published elsewhere.
