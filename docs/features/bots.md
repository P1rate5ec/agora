# Bots

Module `bots`. Web screens: `/bots`. How to switch features on and watch them: [README](README.md).

## What members get

Group admins can add built-in bots (matching, paper of the day, arXiv watch, reading group, skill swap) and members can register their own bots that receive signed webhooks. A bot sees only commands addressed to it unless members choose to share their messages.

## Who can use it

Members read the directory; people register bots; group admins install them; moderators review and suspend third-party bots.

## Settings and keys

- Channel: `AGORA_FEATURE_BOTS` or `bots` in `release_manifest.json`
- `AGORA_SECRETS_KEY` (seals webhook secrets and bot chat keys)
- `AGORA_PUBLIC_BASE_URL`, `AGORA_ZULIP_URL` and `AGORA_MASTODON_URL` are used to refuse webhook addresses that point back at Agora

## What must be on first

- Nothing is required. Some built-in commands use `integrations`; a bot says so when a module it needs is off.
- Someone to work the "Bots" review queue

## What starts running

- Worker jobs: `bots.retry_deliveries` (every minute), `bots.purge` (every hour), `bots.run_due_ticks` (every 5 minutes)
- Deliveries are retried every minute, old rows purged hourly, scheduled posts run every 5 minutes. The `chat.message` handler sees every group's messages to find commands.

## What to watch

- Staff tab "Bots" on /feature-queues (`GET /v1/bots/review`)
- Notifications `bots.failing` to owners; log lines `bot command %s failed`, `scheduled run failed for`
- Each bot's delivery log (`GET /v1/bots/{bot_id}/deliveries`); side-effect dead letters of the `bots.*` kinds

## Member questions

**Can a bot read our whole group?**
Only if a group admin turned that on and only messages from members who turned on sharing for that bot. In a humans-only group a third-party bot receives nothing.

**My bot stopped receiving.**
Check its delivery log. It must answer on https port 443 within 5 seconds; after repeated failures it gets one probe at a time.

**I lost the webhook secret.**
Rotate it: the old and new secrets both sign for up to 72 hours.

**Can I message a bot privately?**
Yes, from the bot's page. Built-in bots work in groups and say so in a direct message.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `bots.retry_deliveries`, `bots.run_due_ticks`.
- These jobs keep running: `bots.purge`.
- `bots.purge` keeps running (old delivery bodies and logs still expire), and a member leaving a group still takes their private bots out of it.

## Export and deletion

- Export includes the member's bots and sharing choices. Deleting the account deletes their bots: addresses and secrets erased, removed from every group.
- The member's data download includes this feature's records even while it is off.

## Limits

- 5 bots per owner, 10 registrations a day, 10 bots per group, 20 deliveries a minute per bot and group, delivery log 14 days. Developer guide: docs/bots.md.
