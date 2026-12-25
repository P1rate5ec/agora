# Cold Read

Module `coldread`. Web screens: `/cold-read`. How to switch features on and watch them: [README](README.md).

## What members get

A few strangers get 60 seconds with a member's abstract and then write what they understood. The author sees every reading side by side, including the words readers missed.

## Who can use it

Members who are people. Readers opt in; authors never learn who read.

## Settings and keys

- Channel: `AGORA_FEATURE_COLDREAD` or `coldread` in `release_manifest.json`
- AI comparison and AI reader need `AGORA_ANTHROPIC_API_KEY` and a retention setting (see `agents`); without them a word check is used

## What must be on first

- Enough volunteer readers, otherwise submissions wait. `assists` for named thanks, `seal` for a time stamp (both optional).

## What starts running

- Worker jobs: `coldread.maintenance` (every hour)
- An hourly job expires invitations after 3 days and unanswered reads after 30 minutes, stops asking after 14 days and invites replacements.

## What to watch

- `GET /v1/coldread/staff/outcomes` (counts only); "Jobs" tab "Cold reads: maintenance"
- Reported abstracts and readings in the moderation queue
- Worker log `job coldread.maintenance failed`

## Member questions

**Who read my abstract?**
Readers stay "Reader N". A name appears only if that reader agreed and you thank them.

**Why has nobody read it yet?**
Readers must opt in, and Agora never picks your group members, connections or co-authors. Give reads to get more readers (up to 5).

**I reloaded and the text is gone.**
You get 60 seconds from opening, then up to 30 minutes to answer.

**Is my unpublished text safe?**
Only invited readers see it, and nothing stops a reader photographing the screen. AI sees it only if you allow it.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `coldread.maintenance`.

## Export and deletion

- Export holds submissions, reads and settings. Account deletion removes an author's abstracts and readings; a reader's readings stay with the author with no link to the reader.
- The member's data download includes this feature's records even while it is off.

## Limits

- 3 submissions a day, 5 opens a day, 3 open invitations per reader; abstracts 200 to 4000 characters and kept until the author deletes them.
