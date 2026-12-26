# Race Radar

Module `raceradar`. Web screens: `/race-radar`. How to switch features on and watch them: [README](README.md).

## What members get

A group is told when a new public preprint, or (only if both agree) another group's private work, is close to one of its drafts, without anyone's draft being shown. The draft text never leaves the browser; only scrambled word codes do.

## Who can use it

Group admins add drafts and consent; members see alerts.

## Settings and keys

- Channel: `AGORA_FEATURE_RACERADAR` or `raceradar` in `release_manifest.json`
- `AGORA_SECRETS_KEY` (keeps the word tags; if it changes, drafts must be added again)
- `AGORA_INTEGRATIONS_LIVE` = `1` to read arXiv; otherwise no real preprints are checked

## What must be on first

- Nothing is required. `seal` records each step.

## What starts running

- Worker jobs: `raceradar.retry_preprints` (every hour), `raceradar.run_daily` (every day)
- A daily job reads new preprints and compares drafts; an hourly job retries failed areas.

## What to watch

- `GET /v1/raceradar/admin/stats` (counts, including `preprints_live`, `areas_failing`, `areas_cut_short`)
- "Jobs" tab "Race radar: daily run"
- Log lines `preprint source unavailable`, `too many preprints`

## Member questions

**Can Agora read our draft?**
The text is not sent. Whoever runs the server could still test guessed words, so it is not end-to-end secrecy.

**We got no alert but a paper overlaps.**
Matching is by shared words; a paraphrase is missed.

**Who is the other group?**
Names appear only if both groups' admins agree within 14 days.

**Why is our alert unreadable?**
The server key changed; add the draft again.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `raceradar.retry_preprints`, `raceradar.run_daily`.
- Drafts stay; nothing is compared until it is on again.

## Export and deletion

- Export holds the member's part. Account deletion is handled by `delete_user_data`; a group with nobody left is forgotten.
- The member's data download includes this feature's records even while it is off.

## Limits

- At least 25 distinct words per draft; 5 drafts a day, 10 active and 3 matched per group.
