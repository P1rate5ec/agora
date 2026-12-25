# securemsg: messages encrypted on members' devices (OpenPGP; post-quantum suite off by default)

Private one-to-one and small-group messages, encrypted on the sender's device for the recipients' devices. Keys are made
and kept there. Read this together with *What the server still sees* and *Known limits*: the web app itself comes from Agora, and
members are told so in the wording kept in `web/src/content/secureMessages.ts`. The server is a key directory plus a sealed mailbox: it stores public keys and opaque ciphertext, deletes each item
when the recipient device acknowledges it, and purges anything undelivered after `AGORA_SECUREMSG_RETENTION_DAYS`
(default 14, max 30).

**Why this is not inside the chat engine.** The chat engine runs unmodified and stores messages in plaintext, and its
admins and backups can read them. Secure messages therefore never pass through it, not even as ciphertext (that would
still leak who talks to whom into its logs). They live only in this module. Group chat and topic streams stay in the
chat engine and must be described to members as "private to the group", not "end-to-end encrypted".

**Status: prototype. Unaudited. Needs an outside cryptography review before any member relies on it.** Tested with unit
tests, Postgres race tests, shared Python/web vectors, and keys, signatures and messages made by openpgp.js and GnuPG.
The package for that reviewer is `docs/security/SECUREMSG_REVIEW_PACKAGE.md`.

## Files
`policy` limits and who may reach whom · `devices`, `history` keys · `groups` · `mailbox` · `lifecycle` expiry, bans, deletion,
export, reports · `pgp`, `pgpkeys` a strict reader for public OpenPGP data · `service` the front door. `protocol` and `envelope` are
references for members' devices; the server never opens a message.

## Two modes
| Mode | Who it is for | Crypto | Quantum-safe |
|---|---|---|---|
| `openpgp` (live) | every member, with a key made in the app or brought from GnuPG, Sequoia, Proton or Thunderbird | v4 or v6 keys (rules below); the web and phone clients make RFC 9580 v6 Curve25519 keys, AEAD, sign-then-encrypt | No |
| `agora-e2e/v1` ("PQ hybrid", refused unless `AGORA_SECUREMSG_PQ=1`) | nobody yet: kept and tested | X-Wing KEM (ML-KEM-768 + X25519), Ed25519 AND ML-DSA-65 signatures, HKDF-SHA256, AES-256-GCM | Confidentiality and signatures hybrid |

Everything below (proof, approval, history, groups, limits) is the same for both.

## Devices and keys
- **Proof.** A key is accepted only with a signature by that key over `agora-securemsg/register/v1|user|suite|fingerprint|nonce`;
  the nonce is single use, lasts 10 minutes, and asking for one needs a fresh sign-in. One key belongs to one member for good.
- **States.** A member's first device is active at once. Every later one is `pending` (no mail, not listed to anyone) until
  a device the member already uses signs `agora-securemsg/approve/v1|user|approver device|approver fpr|new device|new fpr|nonce`,
  or until **recovery**: the new device asks to take over, all devices are notified, and after `AGORA_SECUREMSG_RECOVERY_HOURS`
  (default 24, 1 to 168) it may replace every other device, unless one of them removed it first. Removing all devices does not
  shorten this. Registering a key that is still one of my live devices (restore from a backup) gives the same device back.
- **History.** Every added, approved, reset and removed device is an entry in an append-only list per member. Each entry
  holds the hash of the previous one, and an approval holds the approving signature. Contacts pin the last hash they saw.
- **Removing** a device deletes the mail waiting for it. Mail it already sent stays readable: each inbox item carries the
  sending device's public key. A removed device's row goes 30 days later, once no queued mail needs it.
- **What an OpenPGP key may contain** (`pgpkeys.py`). Signing with Ed25519, Ed448, NIST P-256/384/521 or RSA of at least 3072 bits;
  a valid encryption part of like strength; all self-signatures valid; not revoked; no end date within 7 days. To keep
  names out of the directory, the only user id allowed is `Agora member`, and other people's signatures, photos, notes, links
  and armor comments are refused. A brought key keeps its fingerprint, so anyone who knows that key from elsewhere can recognise it.
  Private keys are refused, whatever label they carry. A key with a new end date can replace itself (`PUT /devices/{id}/key`).

## Who can write to whom
- Direct: the other person is a connection, or shares a group with me that is not self-join.
- Small groups (up to 10 people): the owner invites people they may contact, and each person accepts before anything reaches them.
  Joined members may then write to each other in that conversation only. A declined invitation is not sent again; the invitee can
  still accept it. Only the owner invites and removes; when the owner leaves, the longest-standing member takes over.
- Always: both accounts in good standing, no block either way, and the rule for younger members (`moderation.api.may_reach`).
  Checked when sending, when listing keys and again when fetching.
- Mail from a paused account is held back until the account returns or the mail expires. A ban deletes what the member sent. A block
  deletes what waits between the two, in both directions. Ending a connection does not delete mail already sent.

## Limits
Per device mailbox: 2000 items / 60 MB, and 300 items / 12 MB from one sender; a full mailbox is skipped (`skipped`) and only stops
the send when nobody can be reached. Pages: 100 items or about 2 MB. Per member and day: 10 device registrations, 3000 messages, 20 groups,
50 invitations, 20 reports; 30 nonces an hour. 10 devices. Message ids are unique per sender, and repeating a send is safe.

## Message format `agora-pgp/v2` (reference `envelope.py`, vectors `services/tests/securemsg/agora-pgp-v2.json`)
The signed OpenPGP text (binary literal, empty file name, no compression, one signature by the sending device's key) is
`u32be(length) || json || zeros` up to the first of 256, 1024, 4096, 16384, 65536, 262144 bytes, so the server learns a size class only.
`json` is canonical (sorted keys, `,` `:`, UTF-8 unescaped, integers only):
`{"v":2,"t":"agora-pgp/v2","conv","msg","from":{"user","device","fpr"},"to":[{"user","device","fpr"}, sorted by device],"sent":ms,`
`"expires_at":ms|null,"group":null|{"title","members":[sorted],"version"},"body"}`.
A reader decodes strictly: the bytes must equal the canonical form of what they contain, exact fields and types, limits on every value,
no plain-text fallback. Then (`check_received`) the sender, device and key must be the pinned one that verified the signature;
`conv` and `msg` must equal the header; my device must be listed with my key; direct and group conversations never mix; and
`(sender, msg)` must be new. `sent` must be at most 5 minutes ahead and 31 days old; the web client keeps a message that fails only this
test aside, still encrypted and not shown, and looks again later, because the wrong clock may be the reader's own. A message signed by a
device its owner removed is accepted only if it was written before the reader noticed the removal. Readers remember seen ids for 32 days, deleted and expired ones too.
In PQ mode the same JSON (unpadded; that protocol pads) is the `body` of its inner message.

## Protocol `agora-e2e/v1` (implement byte-exact; references: `protocol.py`, `web/src/lib/securemsg/protocol.ts`)
Base64 = standard alphabet with padding. `canonical(x)` = JSON, keys sorted, separators `,` `:`, UTF-8, no ASCII escaping.

1. **Device keys** (made on the device, never uploaded): Ed25519 seed (32 B), ML-DSA-65 seed (32 B), and signed
   **prekeys**, each an X-Wing seed (32 B) with a random id. X-Wing key generation follows the draft: `SHAKE256(seed, 96)`,
   bytes 0..63 = ML-KEM-768 seed (d||z), 64..95 = X25519 private key; public key = `pk_M (1184) || pk_X (32)` = 1216 B.
2. **Bundle** (public, `POST /v1/securemsg/devices`):
   `{"suite","ik_ed25519","ik_mldsa65","prekey":{"id","pk","sig":{"ed25519","mldsa65"}}}`, both signatures over
   `"agora-e2e/v1|prekey|" + id + "|" + pk`. Both must verify (the server checks too). Rotate the prekey about weekly
   (`PUT /devices/{id}/prekey`, identity keys must not change); keep the last 3 seeds, erase older ones.
3. **Send.** `header = {"v":1,"suite":"agora-e2e/v1","conv":<client random id>,"msg":<16 random bytes, urlsafe b64>}`,
   `aad = canonical(header)`. `inner = {"from_user","from_device","sent","body","recipients":[sorted device ids]}`;
   `inner.sig` = hybrid signature over `"agora-e2e/v1|msg|" + SHA256(aad) + SHA256(canonical(inner without sig))`.
   Pad `canonical(inner)` as `u32be(len) || data || zeros` up to the first bucket of 256, 1 KiB, 4 KiB, 16 KiB,
   64 KiB, 256 KiB. `ciphertext = AES-256-GCM(K, nonce, padded, aad)` with random 32-byte K and 12-byte nonce.
   For each recipient device (include your own other devices): `(ss, kem_ct) = XWing.Encaps(prekey.pk)`,
   `kek = HKDF-SHA256(ikm=ss, salt=SHA256(aad), info="agora-e2e/v1|wrap|" + device_id + "|" + prekey.id, 32)`,
   `wrapped_key = {"prekey", "kem_ct", "nonce", "ct": AES-256-GCM(kek, nonce, K, aad)}`.
4. **Receive.** Find the prekey seed, decapsulate, unwrap K, decrypt, unpad, verify the hybrid signature with the
   sender device's identity keys, check `from_user` equals the server's `sender_user_id` and that your device id is
   in `recipients`. Any failure: show nothing.
5. **Safety number.** Per user: `h = "agora-e2e/v1|fp|" + user_id`; for each device's `ik_ed25519||ik_mldsa65`
   (sorted bytewise) `h = SHA512(h || key)`; `fp = SHA512(h)[:30]`. The number is the two fps sorted, each cut into six
   5-byte chunks, each `int % 100000` as 5 digits: 60 digits. It changes when a device is added or removed, never on
   prekey rotation. Clients must show a clear warning when a verified contact's number changes. The web client also draws the number as
   a QR code (numeric mode, the 60 digits and nothing else).

## Routes (under /v1/securemsg; members only, AI agents are refused)
Other people's ids and group ids travel in request bodies only, never in URLs, so access logs cannot record who looked up whom.
Refusals are `{"code","message"}` in `detail`. Ids with control characters are a 422.
- `GET /config` suites, limits, waiting times.
- `POST /devices/challenge {purpose}` · `POST /devices` · `GET /devices/me` · `PUT /devices/{id}/name|key|prekey` · `DELETE /devices/{id}`
- `POST /devices/approve` · `POST /devices/recover` · `POST /devices/recover/finish`
- `POST /bundles/query {user_ids, conv?}` keys, names and history head of people I may write to; others are left out silently.
- `POST /history/query {user_id, conv?, after_seq?}` · `POST /contacts/query {q?}` people I can start with, by name.
- `POST /conversations/new-id` · `GET /groups` · `POST /groups` · `POST /groups/accept|decline|leave|invite|remove`
- `POST /messages {mode, header, nonce, ciphertext, sender_device_id, deliveries, expires_in_seconds?}`: the header is exactly
  `{v,suite,conv,msg}` with plain ids; the ciphertext must have the packet layout of an encrypted message. Unknown and not-allowed devices get the same answer.
- `POST /inbox/fetch {device_id, limit?, after?}` · `POST /inbox/ack {device_id, delivery_ids}` (deletes)
- `POST /reports {user_id, reason, note?, messages}` a report to Agora staff with only the messages the member picked. It becomes an
  ordinary moderation report, marked as text Agora cannot check. There is no staff route in this module.

## What the server still sees (be honest with members)
Who sends to whom and when; conversation ids, so which messages belong together; who is in a small group; each message's size class
and expiry; number of devices, when they were added or removed and the day each was last used; device names the member typed;
recipients' key ids inside OpenPGP messages; IP addresses (unless they use Tor or a VPN).
It does not see content, group titles, the sender's signature, read status or the exact length.

## Known limits and the plan
- **OpenPGP mode has no forward secrecy**: whoever gets a device's private key can open every message they kept a copy of. The PQ suite
  limits this to the life of a prekey (about a week). Neither heals after a compromise. Later: MLS (RFC 9420) with
  the IETF ML-KEM suites, via an audited library.
- The server hands out keys. Clients protect members by pinning keys and history and by comparing safety numbers. There is no public
  key-transparency log, so two people who never compare could be shown different histories. A member's own devices check their own
  list too, and say so when it holds a device or an order of events they do not recognise.
- The server can delay mail or hold it back, and recipients are not told that something is missing.
- Sender identity is visible to the server (no sealed sender yet).
- Packet checks prove the layout of an encrypted message, not that the content is encrypted well: that is up to the sending app.
- Client storage, backup and lock are described in `docs/security/WEB_CLIENT.md` (web) and `mobile/lib/agora/README.md` (phone). Cryptography in JavaScript and Dart cannot
  promise constant-time behaviour.
- `@noble/post-quantum` (web) is self-audited only; pyca/cryptography (OpenSSL 3.5+) is used on Python.

## api.py
- `has_secure_device(db, user_id) -> bool`
- `export_user_data(db, user_id) -> dict`: devices, device history, groups, and counts of waiting mail (never ciphertext)
- `PERIODIC_JOBS`: `securemsg.purge_expired` hourly: expired mail, messages without recipients, used nonces, devices and invitations left
  unanswered for 30 days, removed devices. It touches only this module's tables and needs no other module.

## Events
Publishes `securemsg.device_changed {user_id}` and `notify` (`securemsg.new`, `new_device`, `device_approved`, `recovery`, `group_invite`): no names
and no content; one `securemsg.new` covers ten minutes, and none is sent for a sender the member muted.
Consumes `user.deleted` (erases everything), `user.banned`, `moderation.blocked` (both delete waiting mail).
