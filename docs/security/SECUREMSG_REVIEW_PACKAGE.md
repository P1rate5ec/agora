# Secure messages: package for an outside cryptography reviewer

Status: prototype, written and reviewed inside the project only. Members see this warning until a review is done:
"New, and not yet checked by outside security experts." This page says what to look at, what is promised, what is not,
and how to run everything. The exact formats are in `services/agora/modules/securemsg/README.md`.

## What it is
One-to-one messages and groups of up to 10. Keys are made on members' devices. The server is a key directory and a
mailbox of ciphertext that is emptied when a device collects it. There is no server-side copy to sync from: each device keeps its own
sealed archive. Two suites share all rules about devices, trust and groups:

| Suite | State | Primitives |
|---|---|---|
| `openpgp` with signed text `agora-pgp/v2` | default | OpenPGP.js 6: v6 Ed25519 and X25519 keys, AEAD, sign-then-encrypt. Members may bring their own key |
| `agora-e2e/v1` | refused unless the operator sets `AGORA_SECUREMSG_PQ=1` | X-Wing (ML-KEM-768 + X25519), Ed25519 and ML-DSA-65 together, HKDF-SHA256, AES-256-GCM |

The archive: a random AES-256-GCM key, wrapped with Argon2id (64 MiB, 3 passes) from a passphrase, sealed again
by a non-extractable WebCrypto key of that browser. Backups use the passphrase wrap only.

## Threat model
| Who | Meant to hold | Not meant to hold |
|---|---|---|
| Server or database reader | text, group titles, read state, exact length stay unknown | who, whom, when, size class, group membership, device names |
| Server that lies (keys, lists, history, mail) | a changed or added key stops sending until the member decides; replayed, moved, edited or re-dated mail is refused or kept aside; a rewritten history raises an alarm | first contact before the safety number is compared; withheld or delayed mail; two people shown different histories who never compare |
| Server that ships changed app code | nothing | everything: the web app is delivered by the server |
| Malicious contact | malformed, compressed, oversized or odd input is refused without harm; text is shown as text; mailbox shares per sender are capped | copying or forwarding what they were sent |
| Signed-in session without the passphrase | no messages; a new device waits for approval by an old one, or 24 hours with notices to all devices | starting that wait, removing devices, deleting waiting mail |
| Stolen device, locked | text stays sealed; the attacker has to guess the passphrase, with that browser profile in hand | account id, counts, rough sizes, times (listed in `WEB_CLIENT.md`) |
| Stolen device, unlocked, or script running in the page | nothing | everything on that device |

Not promised: forward secrecy or recovery after a compromise in the OpenPGP suite, deniability, hiding the sender from the
server, constant-time JavaScript, key transparency.

## Where to look
| Question | Code |
|---|---|
| Is the signed envelope unambiguous, and complete? | `web/src/lib/securemsg/envelope.ts`, `services/agora/modules/securemsg/envelope.py` |
| Is OpenPGP.js used safely (one signature, no compression, pinned key, own time checks)? | `web/src/lib/securemsg/pgp.ts` |
| Pinning, approval signatures, hash-chained history | `trust.ts`, `directory.ts`; server `devices.py`, `history.py` |
| Receiving: what is refused, kept aside, acknowledged, and in which order it is stored | `receive.ts`, `vault.ts` |
| Set-up, recovery and restore | `enroll.ts`, `backup.ts`; server `devices.py` |
| Groups: who may add people, what each device confirms itself | `groups.ts`; server `groups.py` |
| Public-key reader for untrusted input | server `pgp.py`, `pgpkeys.py` |
| Hybrid suite: combiner, signature binding, prekey life, padding | `protocol.ts`, `protocol.py` |
| Safety number and its QR code | `trust.ts`, `protocol.ts`, `qr.ts` |

(`*.ts` without a path is in `web/src/lib/securemsg/`, server files are in `services/agora/modules/securemsg/`.)

## Questions we would like answered
1. Is sign-then-encrypt with the recipients, conversation and message id inside the signature enough against re-use of a message in another setting?
2. Is a 60-digit number made with SHA-512 over sorted keys, iterated once per key, adequate for the comparison members make?
3. Is the 24-hour takeover, with notices, the right balance for people who lose every device?
4. Is the X-Wing use, with the key bound to device and prekey ids through HKDF, sound, and should RFC 9980 OpenPGP replace this suite instead?
5. Is the two-layer archive (Argon2id, then a browser-bound key) described correctly, and are the parameters reasonable for phones?

## Running the tests
Nothing below needs the network, an account or a real service.
```
cd services && .venv/bin/pytest tests/securemsg -q                    # in-memory SQLite
AGORA_TEST_DATABASE_URL=postgresql+psycopg://user@127.0.0.1/testdb \
  .venv/bin/pytest tests/pg/test_securemsg_concurrency.py -q         # races, on a scratch Postgres database
cd web && npx vitest run src/lib/securemsg src/lib/keystore src/components/__tests__/securemsg.test.tsx \
  src/components/__tests__/securemsg-review.test.tsx
```
- Shared vectors, read by both sides: `agora-pgp-v2.json`, `ts_vector.json` (made by the web code) in `services/tests/securemsg/`, and
  `py-vector.json` (made by the Python code) in `web/src/lib/securemsg/__fixtures__/`.
- `web/src/lib/securemsg/__tests__/review.test.ts` plays a dishonest server and a hostile contact against the real client code.
- To see it live: run the API with `AGORA_ENV=dev AGORA_DEV_AUTH=true AGORA_FEATURES_ENABLED=all` on a scratch database and
  the web app with `NEXT_PUBLIC_API_URL` pointing at it, then open `/secure` in two browser profiles.

Please send findings to the project privately, not in a public issue.
