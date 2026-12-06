# vault: Idea Vault with proof of priority

A private space for unpublished ideas and data (spec: Standout 1; privacy promise, Encryption bullet).
**End-to-end encrypted**: the server stores only client-encrypted ciphertext, wrapped keys and the SHA-256 the
client supplies. Each entry gets a hash-only seal (`seal.api.seal_hash`), so the timestamp proves the content
existed no later than that time, without the server ever seeing it. Entries can be shared with one connection,
view-only, watermarked and expiring.

**Needs an external security review before launch** (see docs/NEEDS_HUMAN.md). Known limits: the server cannot
check that the supplied sha256 matches the plaintext (the owner can check, and a third party can check once the
content is disclosed); "view-only" and the watermark are enforced by honest clients only (a recipient can always
screenshot); no forward secrecy for identity keys; one identity key per user (multi-device key sync is TODO);
public keys are trust-on-first-use (no key verification UI yet); revocation cannot un-see content already opened; replacing a key with `PUT /keys/me` makes envelopes wrapped to the old key unreadable, so clients must re-wrap their entry keys first.

## Crypto protocol `agora-vault/v1` (implement this byte-exact on web and mobile)
Primitives: X25519, HKDF-SHA256, AES-256-GCM (12-byte nonce, 16-byte tag appended to ciphertext, as WebCrypto
and libsodium's `crypto_aead_aes256gcm` / `cryptography`'s AESGCM produce). Base64 = standard alphabet with padding.
Python reference implementation: `protocol.py` (used by the tests).

1. **Identity key**: each user generates an X25519 key pair on the device; the private key never leaves it
   (store in Keychain/Keystore/IndexedDB non-extractable where possible). Register the public key (raw 32 bytes,
   base64): `PUT /v1/vault/keys/me {"public_key"}`.
2. **Entry key** `K`: 32 random bytes per entry.
3. **Content**: `nonce` = 12 random bytes; `ciphertext = AES-256-GCM(K, nonce, plaintext, aad="agora-vault/v1|content")`.
   `sha256 = hex(SHA-256(plaintext))`, lowercase. Optional `encrypted_meta` (for example a title) is
   `{"nonce": b64, "ct": b64}` with `AES-256-GCM(K, nonce, utf8 JSON, aad="agora-vault/v1|meta")`; the server stores it opaque.
4. **Wrap `K` to a public key `R`** (used for the owner's own copy and for each share):
   ```
   (e, E) = fresh ephemeral X25519 key pair          E, R = raw 32-byte public keys
   ss     = X25519(e, R)
   kek    = HKDF-SHA256(ikm=ss, salt=E || R, info="agora-vault/v1|wrap", length=32)
   n      = 12 random bytes
   ct     = AES-256-GCM(kek, n, K, aad=E || R)
   envelope = {"v": 1, "alg": "x25519-hkdf-sha256-aes256gcm", "epk": b64(E), "nonce": b64(n), "ct": b64(ct)}
   ```
   Unwrap with the private key `r`: `ss = X25519(r, E)`, same HKDF and AES-GCM with `aad = E || R` (R = own public key).
5. **Create**: `POST /v1/vault/entries {ciphertext, nonce, owner_wrapped_key: envelope-to-self, sha256, kind, encrypted_meta?}`.
6. **Share**: fetch the recipient's key `GET /v1/vault/keys/{user_id}` (only visible between connections), unwrap `K`
   locally, wrap it to the recipient, `POST /v1/vault/entries/{id}/shares {recipient_id, wrapped_key, expires_in_hours | expires_at}`.
7. **Open a share**: `GET /v1/vault/shares/{id}/content` returns ciphertext, nonce, wrapped_key (to the recipient),
   `watermark_id`. Clients must render the watermark id (and the viewer's name) over every view, disable
   export/copy, and drop decrypted content from memory when closed.

## Routes (under /v1)
- `PUT /vault/keys/me` (human) register/replace own X25519 public key
- `GET /vault/keys/{user_id}` self or a connection (not blocked), else 404
- `POST /vault/entries` create (returns id, sha256, seal_id, timestamp; no content echo)
- `GET /vault/entries` own list (no content) / `GET /vault/entries/{id}` own entry with ciphertext
- `DELETE /vault/entries/{id}` (human) delete entry and its shares; the seal (bare hash) remains as evidence
- `GET /vault/entries/{id}/proof` seal proof bundle (offline-verifiable, see seal README)
- `POST /vault/entries/{id}/shares` (human) share with a connection; max 90 days, default 72 h
- `GET /vault/entries/{id}/shares`, `GET /vault/entries/{id}/access-log` owner only
- `POST /vault/shares/{id}/revoke` owner only
- `GET /vault/shared-with-me` active shares for me
- `GET /vault/shares/{id}/content` recipient only; 410 when expired/revoked/blocked (logged as denied_*)

## api.py
- `public_key(db, user_id) -> str | None`
- `entry_seal_id(db, entry_id) -> str | None`
- `entry_owner_id(db, entry_id) -> str | None` (read-only; lets a caller check ownership before citing an entry.
  A share is view-only and gives the recipient no right to cite the entry or see its seal)
- `export_user_data(db, user_id) -> dict` (ciphertext as stored; only the user's client can decrypt)
- `delete_user_data(db, user_id) -> None`

## Events
Publishes `vault.entry_created` {entry_id, owner_id, seal_id}, `vault.shared` {share_id, entry_id, owner_id,
recipient_id} (+ notification `vault.shared` to the recipient). Consumes `user.deleted` (deletes entries,
shares to/from the user, and the key; seals stay as anonymised hashes via the seal module).

## Depends on
`seal.api.seal_hash/get_seal/proof_bundle`, `requests.api.are_connected` (fails closed if missing),
`moderation.api.is_blocked`.
