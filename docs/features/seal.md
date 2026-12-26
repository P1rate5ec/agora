# Seals

Module `seal`. Web screens: `/seals`. How to switch features on and watch them: [README](README.md).

## What members get

A member fingerprints a file (hashed on their device) so they can show later that it existed at that time, without showing it, and can set rules for when it opens. It is evidence, not a patent or legal advice.

## Who can use it

Members; agents cannot create payload seals or approve.

## Settings and keys

- Channel: `AGORA_FEATURE_SEAL` or `seal` in `release_manifest.json`
- `AGORA_SEAL_SERVER_KEY` with `AGORA_SEAL_SERVER_KEY_VERSION` and `AGORA_SEAL_SERVER_KEYS_OLD` (without the key production refuses to store content or codes)
- One of `AGORA_SEAL_TSA_URL` (with `AGORA_SEAL_TSA_CA_FILE`) or `AGORA_SEAL_OTS_CALENDARS`, with `AGORA_SEAL_TIMESTAMP_NETWORK`; or accept self-attestation with `AGORA_SEAL_ALLOW_SELF_ATTESTED`. `AGORA_SEAL_SANDBOX_TIMESTAMP` is for tests only.

## What must be on first

- Nothing. Turn it on before vault, registry and the other features that stamp through it.

## What starts running

- Worker jobs: `seal.upgrade_pending_proofs` (every hour)
- An hourly job fetches outside time stamps and runs due release rules (date, approvals, inactivity).

## What to watch

- `GET /v1/seal/chain/verify` (staff) recomputes the chain
- Log line `proof upgrade failed`; worker log `job seal.upgrade_pending_proofs failed`
- Side-effect dead letters of the time stamp kinds

## Member questions

**Does Agora see my file?**
Not for a fingerprint seal. A stored payload is encrypted on the server, not end to end.

**I lost the secret code.**
A blinded seal cannot be proven without it unless you let Agora keep a copy.

**Why does it say the authority was not checked, or "pending"?**
The outside time stamp is not confirmed yet or has no trusted certificate set.

**Can I erase a seal?**
Content, title and keys are erased; the bare fingerprint stays in the append-only chain without your name.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `seal.upgrade_pending_proofs`.

## Export and deletion

- Export covers own seals and seals naming the member. Deletion erases content and keys; chain entries stay, unlinked.
- The member's data download includes this feature's records even while it is off.

## Limits

- A server operator could rebuild the chain; an outside time stamp or a saved proof file protects against that. Inactivity rules 14 to 3650 days.
