# Has Anyone Tried This?

Module `tally`. Web screens: `/has-anyone-tried`. How to switch features on and watch them: [README](README.md).

## What members get

A member asks one question of every relevant group's private records and gets back a tally with no names. Groups decide whether to answer, just be counted or stay silent.

## Who can use it

Members who are people; group admins can opt a group out.

## Settings and keys

- Channel: `AGORA_FEATURE_TALLY` or `tally` in `release_manifest.json`
- `AGORA_SECRETS_KEY`, `AGORA_INTERNAL_WEBHOOK_SECRET`, `AGORA_EMBEDDING_MODEL` (optional)
- `AGORA_TALLY_MIN_GROUP_AGE_DAYS` (7)

## What must be on first

- Enough active groups, or tallies never reach the minimum. Drafts from notes need `agents`.

## What starts running

- Worker jobs: `tally.tick` (every minute), `tally.purge_expired` (every hour)
- A job every minute sends questions to groups and builds tallies; an hourly job ends old questions.

## What to watch

- Worker log `job tally.tick failed`, `job tally.purge_expired failed`
- Log line `tally draft failed`; reports in moderation
- Notifications `tally.question`, `tally.released`, `tally.ended`

## Member questions

**Which groups did you ask?**
Agora never says which or how many.

**Why is there still no tally?**
It updates at most once a day (UTC midnight) and only when enough groups answered.

**Can a group change its answer?**
No. Nothing records which answer came from which group.

**How does our group opt out?**
A group admin turns it off in the group's settings for this feature.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `tally.tick`.
- These jobs keep running: `tally.purge_expired`.
- `tally.purge_expired` keeps running, so raw answers of ended questions are still deleted.

## Export and deletion

- Export holds the member's questions and notes. Account deletion deletes them; a group's answers carry no person.
- The member's data download includes this feature's records even while it is off.

## Limits

- 5 questions a day, 3 to 20 groups minimum, 50 groups at most, 30 days, 500 notes per group.
