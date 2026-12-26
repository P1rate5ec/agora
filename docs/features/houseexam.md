# House Exam

Module `houseexam`. Web screens: `/house-exam`. How to switch features on and watch them: [README](README.md).

## What members get

A group turns its own past work into a private test and runs new AI models on it, to decide from its own evidence whether to switch. Results compare only the questions both runs answered.

## Who can use it

Group members; group admins approve which models may see questions.

## Settings and keys

- Channel: `AGORA_FEATURE_HOUSEEXAM` or `houseexam` in `release_manifest.json`
- `AGORA_HOUSEEXAM_MASTER_KEY` (required in production, or reads and writes answer 503)
- `AGORA_EGRESS_PROXY`, `AGORA_INTERNAL_WEBHOOK_SECRET`

## What must be on first

- Built-in models need `agents` and an AI key; a group's own model address needs nothing else. Storage on a group server needs `workspaces`.

## What starts running

- Worker jobs: `houseexam.run_due` (every minute)
- A job every minute runs queued exams one question at a time. This spends AI money for built-in models.

## What to watch

- Log lines `exam question failed`, `exam run step failed`
- Worker log `job houseexam.run_due failed`
- Notifications `houseexam.run_failed`, `houseexam.needs_grading`

## Member questions

**Who can see our questions?**
Members of the group, and only the models an admin approved and the person starting the run ticked.

**Why is there no score yet?**
Some answers still wait for a person to mark them.

**Why "inconclusive"?**
Fewer than 5 shared questions, or the difference is not clear enough.

**Is it end-to-end encrypted?**
No. It is encrypted on the server, so whoever runs the server could read it.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `houseexam.run_due`.

## Export and deletion

- Export holds the member's part. Account deletion removes their name from authorship; exams belong to the group.
- The member's data download includes this feature's records even while it is off.

## Limits

- 40 runs a day, 1 MiB and 90 seconds per model reply. Not tried against a commercial model provider.
