# Pilot Match

Module `pilotmatch`. Web screens: `/pilot-match`. How to switch features on and watch them: [README](README.md).

## What members get

Makers of research tools meet labs that want to try them, with the terms agreed first. A lab only receives invites if its admin opted in.

## Who can use it

Members who are people; a group admin accepts for the lab.

## Settings and keys

- Channel: `AGORA_FEATURE_PILOTMATCH` or `pilotmatch` in `release_manifest.json`
- No key.

## What must be on first

- Groups that opted in. Paid pilots need `escrow`; otherwise payment is refused.

## What starts running

- Worker jobs: `pilotmatch.tick` (every day)
- A daily job ends stale invites and reminds labs before the window ends.

## What to watch

- `GET /v1/pilotmatch/metrics` (moderator, counts)
- Worker log `job pilotmatch.tick failed`
- Log lines `people search failed for a pilot`, `no deal card for a pilot`

## Member questions

**Why does my lab get no invites?**
A group admin has to opt in and set a monthly cap.

**Can the maker see who we are?**
Only after you accept, and then the lab's name, not its members.

**Is feedback public?**
Only a verdict your lab publishes, and you can take it back.

**Is this a contract?**
The accepted terms are kept for both sides; it is not legal advice.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `pilotmatch.tick`.

## Export and deletion

- Export holds pilots and invites the member acted on. Account deletion is handled by `delete_user_data`.
- The member's data download includes this feature's records even while it is off.

## Limits

- 1 to 20 target labs; invites end after 14 days without an answer.
