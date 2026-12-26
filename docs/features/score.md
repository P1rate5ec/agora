# Score

Module `score`. Web screens: `/score`. How to switch features on and watch them: [README](README.md).

## What members get

A model owner's group and a private-data owner's group meet in a sealed room, and only an agreed score sheet comes out, signed by both. Then the room is wiped.

## Who can use it

Members who are people; a group admin signs for each side.

## Settings and keys

- Channel: `AGORA_FEATURE_SCORE` or `score` in `release_manifest.json`
- `AGORA_SCORE_SCORER` (`ground` in production) or `AGORA_NEUTRALGROUND_PROVIDER` = `container`
- `AGORA_SCORE_ENTRYPOINT`, `AGORA_SCORE_TIMEOUT_S`, `AGORA_SCORE_MAX_RUNS_PER_PAIR` (3), `AGORA_SCORE_MAX_ATTEMPTS_PER_PAIR` (10), `AGORA_SCORE_PROPOSAL_DAYS` (30)

## What must be on first

- The manifest keeps it off unless these are on: `neutralground`.
- `neutralground` (required by the manifest) with a container host; a price needs `escrow`

## What starts running

- Worker jobs: `score.expire_due` (every hour)
- An hourly job expires unanswered proposals.

## What to watch

- Worker log `job score.expire_due failed`
- Neutral Ground log lines `ground destroy failed`, `neutral ground run failed`

## Member questions

**Can the other side see our model or data?**
No; they see only "ready" or "not ready". The server operator could read staged files.

**Why can we not run again?**
Each pair of groups has a limit on runs and released sheets.

**Why sign without seeing numbers?**
You sign the sheet's fingerprint; it opens to both at once after both signatures.

**Can we score an API-only model?**
No. The room has no network.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `score.expire_due`.

## Export and deletion

- Export and deletion go through `export_user_data` and `delete_user_data`.
- The member's data download includes this feature's records even while it is off.

## Limits

- 1 to 12 numeric fields; standard-library Python, no GPU.
