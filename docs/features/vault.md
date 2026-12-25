# Idea Vault

Module `vault`. Web screens: `/vault`. How to switch features on and watch them: [README](README.md).

## What members get

A private space for unpublished ideas and data, encrypted on the member's device and time-stamped, with view-only, watermarked, expiring shares to one connection. The encryption has not been independently reviewed.

## Who can use it

Members; sharing needs a connection.

## Settings and keys

- Channel: `AGORA_FEATURE_VAULT` or `vault` in `release_manifest.json`
- `AGORA_VAULT_ALLOW_LEGACY_COMMITMENT` (leave unset), `AGORA_UPLOAD_MAX_BODY_BYTES`

## What must be on first

- The manifest keeps it off unless these are on: `seal`.
- `seal` (required by the manifest)
- An external security review before launch; do not call it end-to-end encrypted until then

## What starts running

- Worker jobs: `vault.seal_pending` (every 10 minutes), `vault.close_expired_recovery` (every hour), `vault.forget_dead_keys` (every hour)
- Jobs stamp entries that missed their seal, close expired recovery requests and forget dead keys.

## What to watch

- Log line `seal_failed kind=`; worker log `job vault.seal_pending failed`, `job vault.close_expired_recovery failed`
- Notifications `security.vault_key_changed`, `vault.contact_key_changed`

## Member questions

**I lost my device.**
Use your recovery key or trusted contacts. Without either, nobody can open the vault.

**Can a viewer keep a copy?**
View-only and the watermark rely on honest apps; a screenshot is always possible.

**Why am I warned before sharing with someone?**
Their key changed recently. Compare the safety number first.

**What can Agora see?**
Kind, size, times and who shares with whom; never titles or contents.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `vault.seal_pending`, `vault.close_expired_recovery`, `vault.forget_dead_keys`.

## Export and deletion

- Export holds encrypted entries, shares and key history. Deleting an entry deletes its shares and log; the seal of the salted value stays.
- The member's data download includes this feature's records even while it is off.

## Limits

- 2000 entries, 300 MB and 200 new entries a day per member; no forward secrecy; one identity key per member.
