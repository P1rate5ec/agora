# Favor Loops

Module `favorloops`. Web screens: `/favor-loops`. How to switch features on and watch them: [README](README.md).

## What members get

Members list small favours they can give and need, and a nightly run finds circles of two to four people where everyone helps someone. No money or points are involved.

## Who can use it

Members who are people; agents can only draft listings. Moderators review listings the safety guard holds.

## Settings and keys

- Channel: `AGORA_FEATURE_FAVORLOOPS` or `favorloops` in `release_manifest.json`
- No key.

## What must be on first

- A moderator to work the "Favors" queue. It needs enough listings for loops to close; `assists` records thank-yous.

## What starts running

- Worker jobs: `favorloops.find_loops` (every day)
- A nightly job finds loops and expires old ones; members are notified of proposals.

## What to watch

- Staff tab "Favors" on /feature-queues; "Jobs" tab "Favor loops: find loops"
- Worker log `job favorloops.find_loops failed`
- Notifications `favorloops.review`, `favorloops.draft`

## Member questions

**Why am I not in a loop?**
A loop needs a chain that comes back to you: matching category, enough hours, compatible place. A person joins at most one new loop a night.

**Who are the others?**
Names are shown once everyone accepts; before that you see only the categories.

**Why is my listing "in review"?**
Words about samples, controlled substances, weapons, money or animals are held for a moderator.

**Can I leave?**
Yes. Your own favours close and those listings pause; the others stay open.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `favorloops.find_loops`.
- Open loops stay as they are and cannot be acted on until it is back on; the next run expires old ones.

## Export and deletion

- Export holds listings, loops and messages. Account deletion removes the member's data; loops already on close only their favours.
- The member's data download includes this feature's records even while it is off.

## Limits

- 40 live listings; listings lapse after 90 days; 7 days to answer a proposal; unconfirmed favours close after 60 days. The word-based safety guard is not a compliance check.
