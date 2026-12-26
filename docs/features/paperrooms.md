# Paper Rooms

Module `paperrooms`. Web screens: `/paper-rooms`. How to switch features on and watch them: [README](README.md).

## What members get

Members open a room about one paper with a summary and starter questions, and groups run journal clubs with scheduled meetings, a paper queue and reminders. Literature maps and translation are included.

## Who can use it

Members; rooms take only added people ("mine") or also their connections ("network").

## Settings and keys

- Channel: `AGORA_FEATURE_PAPERROOMS` or `paperrooms` in `release_manifest.json`
- `AGORA_ANTHROPIC_API_KEY` for summaries (through `agents`), `AGORA_WEB_URL`; meeting links use the meeting server settings

## What must be on first

- Nothing is required. Without `agents` or an abstract a room says there is no summary and offers starter questions.

## What starts running

- Worker jobs: `paperrooms.schedule_due_sessions` (every 15 minutes)
- A job every 15 minutes closes finished meetings, schedules clubs set to repeat and sends reminders 24 hours and 1 hour before.

## What to watch

- `GET /v1/paperrooms/admin/outcomes` (counts)
- "Jobs" tab "Paper rooms: schedule clubs"; worker log `job paperrooms.schedule_due_sessions failed`

## Member questions

**Who can join?**
Only those added, or your connections if the room is set to network.

**Is the summary written by AI?**
If so it is labelled. You can hide it, and the host can replace it.

**Why was my paper not found?**
Open the room with details typed in by hand; it is marked as such.

**Can I mute reminders?**
Yes, per club.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `paperrooms.schedule_due_sessions`.
- Scheduled meetings stay recorded but nothing new is scheduled and no reminder is sent.

## Export and deletion

- Export holds rooms and clubs the member took part in. Account deletion is handled by `delete_user_data`.
- The member's data download includes this feature's records even while it is off.

## Limits

- 20 rooms created an hour; 12 upcoming meetings; translation and summary quality untested with a real model.
