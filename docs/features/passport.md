# Agent Passport

Module `passport`. Web screens: `/agent-passport`. How to switch features on and watch them: [README](README.md).

## What members get

A public, signed page saying which AI agent this is, whose it is, what it may do and how it did on tests, plus cards of what other people's agents may ask for and a spending allowance. No money moves in this module.

## Who can use it

Owners of agents manage; anyone can read or check a passport once the module is `ga`.

## Settings and keys

- Channel: `AGORA_FEATURE_PASSPORT` or `passport` in `release_manifest.json`
- `AGORA_PASSPORT_ED25519_SEED` (preferred) or `AGORA_PASSPORT_HMAC_KEY`; without one production answers 503
- `AGORA_PASSPORT_PREVIOUS_KEYS` (old public keys during rotation), `AGORA_PUBLIC_BASE_URL`

## What must be on first

- `agents` or `byoagent`, or there are no agents to describe

## What starts running

- Worker jobs: none.
- No job. Revoking a connected AI switches its allowance and terms off (`byoagent.revoked`).

## What to watch

- Log lines `passport signing is misconfigured`, `has an entry that is not a base64 Ed25519 public key`
- Access log for `/v1/passport/verify`

## Member questions

**Is my real name on it?**
Your display name by default; you can show a verified pen name instead.

**How do I take it down?**
Withdraw it: the page stops working and every copy fails the check at once.

**Is the passport a guarantee?**
No. It states what Agora recorded; it is not legal advice or a certificate.

**Can my agent spend my money?**
Only within an allowance you set, and anything outside it waits for your approval.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export holds passports, terms, allowance and spends. Account deletion erases the member's and their agents' rows.
- The member's data download includes this feature's records even while it is off.

## Limits

- A passport is valid 24 hours. An offline check cannot see a withdrawal.
