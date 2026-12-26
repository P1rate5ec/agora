# Traveling Analysis

Module `travelinganalysis`. Web screens: `/traveling-analysis`. How to switch features on and watch them: [README](README.md).

## What members get

Instead of asking for someone's data, a member sends their analysis to run on it with no network, and only a small results table comes back after the data owner approves it. For non-regulated data only.

## Who can use it

Requesters are people outside the group; the owner group's admins review code, run and release.

## Settings and keys

- Channel: `AGORA_FEATURE_TRAVELINGANALYSIS` or `travelinganalysis` in `release_manifest.json`
- `AGORA_TA_RUNNER` (`container` in production), `AGORA_TA_PACKAGE_DIR`, `AGORA_TA_DATA_DIR`
- `AGORA_TA_TIMEOUT_S`, `AGORA_TA_MAX_RELEASES` (5), `AGORA_TA_MIN_COUNT_FLOOR` (5), `AGORA_TA_STEP_DAYS` (30)

## What must be on first

- The manifest keeps it off unless these are on: `neutralground`.
- `neutralground` (required by the manifest) with a container host; otherwise unavailable (503)

## What starts running

- Worker jobs: `travelinganalysis.expire_due` (every hour), `travelinganalysis.sweep_code` (every hour)
- Hourly jobs expire stale steps and delete stored code.

## What to watch

- Log lines `traveling analysis run failed`, `a code archive could not be deleted`, `traveling analysis was not sealed`
- Worker log `job travelinganalysis.expire_due failed`

## Member questions

**Does my code see the data online?**
No network. Data stays on the server and only the approved table leaves.

**Why are cells hidden?**
Groups smaller than the minimum count are hidden.

**Has it run yet?**
You learn nothing until the owner releases a table.

**Can we use health data?**
No. Regulated data is not supported.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `travelinganalysis.expire_due`, `travelinganalysis.sweep_code`.

## Export and deletion

- Export and deletion go through `export_user_data` and `delete_user_data`; a ban or deletion deletes stored code and unreleased rows.
- The member's data download includes this feature's records even while it is off.

## Limits

- Python standard library only, data up to 200 MB. It runs on Agora's host, so the operator could read it.
