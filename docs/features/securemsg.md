# Secure messages

Module `securemsg`. Web screens: `/secure`. How to switch features on and watch them: [README](README.md).

## What members get

One-to-one and small-group messages encrypted on members' devices, so the server holds only public keys and unreadable mail until it is delivered. It is a prototype that no outside cryptographer has reviewed.

## Who can use it

Members who are people, writing to connections or people who share a group with them.

## Settings and keys

- Channel: `AGORA_FEATURE_SECUREMSG` or `securemsg` in `release_manifest.json`
- `AGORA_SECUREMSG_RETENTION_DAYS` (14, at most 30), `AGORA_SECUREMSG_RECOVERY_HOURS` (24), `AGORA_SECUREMSG_PQ` (leave unset)

## What must be on first

- An outside cryptography review (docs/security/SECUREMSG_REVIEW_PACKAGE.md) and the teen-safety review of contact features (docs/RELEASE.md)

## What starts running

- Worker jobs: `securemsg.purge_expired` (every hour)
- An hourly job purges expired mail, keys and rows.

## What to watch

- Worker log `job securemsg.purge_expired failed`
- Reports in moderation; access log for `/v1/securemsg/*` (429 is a limit, 409 a key or state conflict)

## Member questions

**Why is my new device "pending"?**
Approve it from a device you already use, or wait out recovery (24 hours by default).

**I lost every device. Can I read old messages?**
No. Keys exist only on your devices.

**Is it quantum safe?**
No.

**Why was a message not delivered?**
Undelivered mail is removed after the retention period, and a full mailbox is skipped.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs keep running: `securemsg.purge_expired`.
- `securemsg.purge_expired` keeps running, so waiting mail still expires on time. Nobody can fetch mail while it is off.

## Export and deletion

- Export holds the member's keys and waiting mail records. A ban deletes what they sent; account deletion removes their keys and mail.
- The member's data download includes this feature's records even while it is off.

## Limits

- 10 devices, 10 people a group, 3000 messages a day. The web code comes from Agora, and the screen says so.
