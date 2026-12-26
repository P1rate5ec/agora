# Neutral Ground

Module `neutralground`. Web screens: `/neutral-ground`. How to switch features on and watch them: [README](README.md).

## What members get

Two groups open a temporary room, each brings files, both approve a program, it runs in a sealed container, and a result leaves only when an admin of each group signed it. Then the room is wiped.

## Who can use it

Group admins who are people decide; for non-regulated data only.

## Settings and keys

- Channel: `AGORA_FEATURE_NEUTRALGROUND` or `neutralground` in `release_manifest.json`
- `AGORA_NEUTRALGROUND_PROVIDER` (`container` in production; `fake` is in memory), `AGORA_NEUTRALGROUND_IMAGE`, `AGORA_NEUTRALGROUND_EXECUTOR_URL`, `AGORA_NEUTRALGROUND_JOB_SIGNING_KEY`, `AGORA_NEUTRALGROUND_JOB_VERIFY_KEY`
- With a separate executor host also `AGORA_NEUTRALGROUND_EXECUTOR`, `AGORA_NEUTRALGROUND_EXECUTOR_BIND`, `AGORA_NEUTRALGROUND_EXECUTOR_STATE_DIR`, `AGORA_NEUTRALGROUND_EXECUTOR_ALLOW_HTTP`

## What must be on first

- The manifest keeps it off unless these are on: `seal`.
- `seal` (required by the manifest), a host that can run containers, and the pinned image (docs/RUNBOOK.md)

## What starts running

- Worker jobs: `neutralground.expire_due` (every 15 minutes), `neutralground.sweep_stale_grounds` (every 30 minutes)
- Approved programs run as side effects. Jobs expire rooms (15 minutes) and remove stale containers (30 minutes); these two keep running even when the module is off.

## What to watch

- Log lines `neutral ground run failed`, `ground destroy failed`, `ground sweep failed`, `neutral ground upkeep failed`, `refused envelope`
- Worker log `job neutralground.expire_due failed`; side-effect dead letters of its run and wipe kinds

## Member questions

**Can Agora see our files?**
Whoever operates the server could while the room exists. The room protects your files from the other group and the program, not from the host.

**When are files deleted?**
At expiry, when either admin wipes, or when a group closes. They are removed, not securely overwritten.

**Why can I not see the result size?**
Before both sign only a rough size is shown, so a program cannot leak through it.

**Why did our approval lapse?**
A file changed or the approver is no longer an admin.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs keep running: `neutralground.expire_due`, `neutralground.sweep_stale_grounds`.
- Expiry and sweep jobs keep running, so files are still removed on time.

## Export and deletion

- Export holds the member's sessions. Account deletion is handled by `delete_user_data`; file names, hashes, programs and the log stay with the groups.
- The member's data download includes this feature's records even while it is off.

## Limits

- Rooms 1 to 30 days; 200 files and 1000 MB per group; no network in the run; not attested (no confidential computing).
