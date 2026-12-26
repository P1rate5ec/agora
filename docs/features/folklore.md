# Folklore File

Module `folklore`. Web screens: `/folklore`. How to switch features on and watch them: [README](README.md).

## What members get

Insiders of a field, method or venue record what everyone there knows but nobody writes down, and a statement appears only when enough independent insiders confirm it. Readers never see who wrote or confirmed it.

## Who can use it

Members who are people; only verified insiders of a scope write and review.

## Settings and keys

- Channel: `AGORA_FEATURE_FOLKLORE` or `folklore` in `release_manifest.json`
- `AGORA_FLAG_FOLKLORE` must be `1`, or every route answers 404 "feature not enabled"
- `AGORA_FOLKLORE_K` (confirmations needed; default 5, minimum 3)

## What must be on first

- A lawyer's review of defamation and pile-on risk, and a moderator for reports
- Enough verified insiders per scope, which needs imported research (`integrations`)

## What starts running

- Worker jobs: `folklore.run_maintenance` (every day)
- A daily job asks new insiders to review and changes statuses in batches.

## What to watch

- Staff tab "Folklore" on /feature-queues (hidden and taken-down statements)
- "Jobs" tab "Folklore: re-check entries"; worker log `job folklore.run_maintenance failed`
- Reports with target `folklore_statement` in moderation

## Member questions

**Why is my statement not visible?**
It needs enough confirmations from people not tied to you, and few disputes. It is re-counted once a day.

**Why can I not write about this topic?**
Only people with a verified paper, topic or badge matching the scope are insiders there.

**Can a statement name a person?**
No. Statements about named individuals are refused; the check is not perfect, so report any that slip through.

**Does anyone see I wrote it?**
Other members never do. Agora's operators can, in the database.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `folklore.run_maintenance`.

## Export and deletion

- Export holds the member's statements, votes and reports; account deletion removes them.
- The member's data download includes this feature's records even while it is off.

## Limits

- 5 statements a day; votes count for 365 days. The name check is a tripwire, not a guarantee.
