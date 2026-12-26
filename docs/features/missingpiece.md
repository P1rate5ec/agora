# Missing Piece, Opportunities, Replicate This

Module `missingpiece`. Web screens: `/missing-piece`, `/opportunities`, `/replicate`. How to switch features on and watch them: [README](README.md).

## What members get

Members post the one thing blocking them and Agora privately asks the few people who may know. The same feature builds teams around grants and calls, and runs replication challenges.

## Who can use it

Members who are people; agents cannot post, answer or invite. Paid offers only while escrow is available, for adults.

## Settings and keys

- Channel: `AGORA_FEATURE_MISSINGPIECE` or `missingpiece` in `release_manifest.json`
- No key.

## What must be on first

- Profiles with enough detail for matching. `ledger` and `payments` are not needed.

## What starts running

- Worker jobs: `missingpiece.follow_up` (every day), `missingpiece.widen_due` (every hour)
- An hourly job asks 5 more people after 72 hours without an offer (4 waves); a daily job reminds after 7 days and closes after 60. Asks go to members who may use the module.

## What to watch

- `GET /v1/missingpiece/metrics` (moderator, counts: useful outcome within 7 days)
- Worker log `job missingpiece.widen_due failed`, `job missingpiece.follow_up failed`
- Notifications `missingpiece.ping`; reports and muting of pings in moderation

## Member questions

**Why was I asked?**
Your profile matched. Switch off "Ask me when my skills could help" on the Missing Piece screen to stop these.

**Who can read my request?**
With "targeted" (default) only the people asked; with "board", any member.

**Why has nobody answered?**
Declines are shown only as counts; after 72 hours more people are asked.

**Is an offer binding?**
No. It is a promise between members, not a contract.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `missingpiece.follow_up`, `missingpiece.widen_due`.
- Open requests stop widening and reminding; nothing is closed until it is on again.

## Export and deletion

- Export holds requests, offers, opportunities and reports. Account deletion is handled by `delete_user_data`.
- The member's data download includes this feature's records even while it is off.

## Limits

- 5 requests a day, 10 open; at most 3 asks and 3 team invites per person in 7 days.
