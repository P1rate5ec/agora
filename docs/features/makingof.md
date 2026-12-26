# The Making Of

Module `makingof`. Web screens: `/making-of`. How to switch features on and watch them: [README](README.md).

## What members get

One tap drafts the true, timestamped story behind a paper from evidence the group already has, and the people named approve it before it is posted or kept private. Claims without a supporting record are rejected.

## Who can use it

Group members who are people.

## Settings and keys

- Channel: `AGORA_FEATURE_MAKINGOF` or `makingof` in `release_manifest.json`
- AI drafting needs `agents` and an AI key; without it the draft is plain dated lines

## What must be on first

- Nothing is required. It reads from `publishing`, `ledger`, `ipregistry` and `vault` when they are on, so it is thin without them.

## What starts running

- Worker jobs: none.
- No job. Removed quotes or deleted accounts delete posted threads (retried by the worker).

## What to watch

- Notifications `makingof.approval`, `makingof.published`, `makingof.retracted`
- Side-effect dead letters of the feed

## Member questions

**Who has to approve?**
The paper's authors, everyone whose item is used, everyone named and whoever drafted or edited it.

**Why did approvals disappear?**
Any change to the words clears them.

**Can I take back a published story?**
Yes; unpublishing deletes the posts.

**Are my private notes used?**
Only items you opt in one by one, and only as a timestamp or title.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export holds stories and opt-ins. Account deletion removes quoted posts.
- The member's data download includes this feature's records even while it is off.

## Limits

- 10 drafts and redrafts a day per member. People who were never group members cannot consent.
