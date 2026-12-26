# bots (bot gateway)

Built-in bots, third-party bots over signed webhooks, installs per group, command dispatch and staff review.
The guide for people who write a bot is `docs/bots.md`; its Python and Node examples are run by `tests/bots/test_docs_examples.py`.

## Tables
`bots_bots` (registry, sealed secrets, status, review state), `bots_installs` (settings + built-in bot state),
`bots_calls` (rate limits, no text), `bots_deliveries` (delivery log), `bots_shares` (members who share their ordinary
messages with a bot), `bots_dms` (member-bot conversations), `bots_skills`, `bots_swaps` (Skill Swap).

## Routes (`/v1/bots`)
- `GET /directory` built-in bots first, then public third-party bots with their review label (rejected and suspended ones are left out).
- `POST /` register `{name, webhook_url, description?, commands?, is_public?}`; the answer holds `webhook_secret` ONCE. `GET /mine`.
- `GET /{id}`; `PATCH /{id}` changes only the keys that are sent; `DELETE /{id}` is final. Owner only.
- `POST /{id}/rotate-secret {overlap_hours 0..72, default 24}`: both secrets sign until the overlap ends.
- `POST /{id}/test` queues a test delivery (202); `GET /{id}/deliveries`, `GET /{id}/deliveries/{did}` the log.
- `GET|POST /groups/{gid}`, `PATCH|DELETE /groups/{gid}/{bot_id}`: members read, group admins change.
- `POST /groups/{gid}/{bot_id}/sharing {allow}`: a member's own choice (see "What a bot is sent").
- `POST /{id}/dm`, `GET /dms`: direct messages with a bot.
- Staff (moderator): `GET /review`, `POST /{id}/review {decision, note?}`, `POST /{id}/suspend {reason}`, `POST /{id}/unsuspend`.

Every bot carries `permissions` (what it sees, what it does), `settings_schema` and `help`, so a client needs no
knowledge of single bots. Limits: 5 bots per owner, 10 registrations a day, 10 bots per group, 20 deliveries a minute
per bot and group.

## Life of a third-party bot (`registry.py`, `lifecycle.py`)
| What happens | Result |
|---|---|
| owner turns it off, or deactivates the account | `disabled`, removed from every group, waiting deliveries cancelled; the owner may turn it on again |
| owner banned, or staff suspend the bot | `suspended`, removed from every group; the owner cannot turn it on. Unban or unsuspend makes it `disabled` |
| owner deletes the bot or the account | `deleted`: address and secrets erased, removed everywhere, never comes back |
| made private | removed from groups the owner is not in |
| owner leaves a group | a private bot is removed from that group |

These rules are also checked at every trigger and again just before a delivery or a post (`access.py`), so a missed event does
not let a bot through.

## What a bot is sent (`dispatch.py`, `access.py`)
Subscribes to `chat.message`. `@handle text` or `/command args` goes to the installed bot. Ignored: bots not installed,
senders who are not members, AI agents (so bots cannot loop).
- A `humans_only` group sends nothing to a third-party bot, whatever the trigger. In a `read` group it listens but cannot post.
- `receive_all` (group admin) lets a bot receive ordinary messages, but only from members who turned on sharing for that
  bot. Sharing is off by default, and ends when the member or the bot leaves.
- The sender is a pseudonym that differs per bot, plus the display name.
- Blocks between the sender and the bot's owner stop delivery.

## Deliveries (`deliveries.py`, `webhook.py`)
Queued in the same transaction as the message and sent after commit through the core outbox, once per message and bot.
Headers: `X-Agora-Timestamp`, `X-Agora-Signature` (`sha256=` HMAC of `timestamp.body`, two values during a rotation),
`X-Agora-Delivery` (same on every retry), `X-Agora-Attempt`. Retries after 1, 5 and 15 minutes on time-outs, connection
failures and 408, 425, 429, 5xx; nothing is sent after one hour. After repeated failures a bot gets one probe at a time
and its owner is told. The body is sealed while it waits and erased when the delivery ends. The log is kept 14 days and never holds message text.
Addresses: https on port 443, public hosts only, none of Agora's own. Checked at registration, on every edit and after the name
lookup at each delivery. No redirects, 5 s limit for the whole exchange (headers included), 64 KB answers,
at most 32 exchanges at once per process.
A reply (`{"reply": "text"}`) is checked by moderation, mentions are neutralised, and it is posted with a third-party label.

## Chat accounts (`identity.py`, `posting.py`)
Each bot has its own chat account, made after commit through the chat bridge. Its key is stored sealed. The account joins
the group's private channel on install and leaves on removal. Posts go through the outbox, sealed, and are dropped after 2 hours.

## Built-in bots (`builtin/`)
- Matcher: `/match [need]`. Uses public profile facts the asking member may see, and answers in a direct message.
- Paper of the day: `/paper`. arXiv watcher: `/arxiv add|remove|list`. Both use `integrations`.
- Reading group: `/readinggroup` or `/rg propose|vote|status|confirm|cancel`.
- Skill Swap: `/swap offer|want|list|remove|match|schedule|done|rep`.
Settings are declared per bot and validated by `schema.py`. When a module a bot needs is off, the bot says so in plain words
and keeps working otherwise. Scheduled posts run from `run_due_ticks`, each due time claimed once.

## Direct messages (`dm.py`)
Members cannot start a conversation with a bot in the chat engine, so `POST /{id}/dm` opens one with exactly the member, the bot
and the bridge bot. One per member and bot. Access is checked again on each message. Built-in bots work in groups: in a direct message they explain where to use them.

## api.py
`run_due_ticks(db, now=None) -> int`, `bot_directory(db) -> list[dict]`, `teach_back_reputation(db, user_id, group_id=None) -> int`,
`export_user_data(db, user_id) -> dict`. Periodic jobs: `bots.retry_deliveries` (60 s), `bots.purge` (hourly).

## Events
Publishes `bots.registered`, `bots.removed`, `bots.installed`, `bots.uninstalled`, `bots.reviewed`, `bots.suspended`, `bots.unsuspended`.
Consumes `chat.message`, `user.deleted`, `user.deactivated`, `user.banned`, `user.unbanned`, `group.member_left`,
`group.ai_policy_changed`, `group.archived`, `group.channel_ready`.
Notifications: `bots.installed` (members), `bots.removed` (group admins), `bots.failing` and `bots.status` (owner).

## Not built
No LLM use. Reading group times use public time zones only (no availability). The directory has no ratings or search.
