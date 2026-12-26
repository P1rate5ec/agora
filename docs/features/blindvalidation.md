# Blind Validation

Module `blindvalidation`. Web screens: `/blind-validation`. How to switch features on and watch them: [README](README.md).

## What members get

A team seals its prediction, an independent lab runs an agreed protocol without seeing it, and both are opened together. The outcome is published whatever it is; studies can be unpaid or paid through escrow.

## Who can use it

Adults who are people for every action; AI agents may only read. Outsiders get "not found" on a study.

## Settings and keys

- Channel: `AGORA_FEATURE_BLINDVALIDATION` or `blindvalidation` in `release_manifest.json`
- `AGORA_FLAG_BLINDVALIDATION` must be `1`, or every route answers 404 even when the module is on

## What must be on first

- The manifest keeps it off unless these are on: `seal`.
- `seal` (required by the manifest). Paid studies also need `escrow` and the payment gate; unpaid ones (price 0) do not.
- A lawyer's review of service agreements before launch (see the module README)

## What starts running

- Worker jobs: `blindvalidation.advance_due` (every 15 minutes)
- The job every 15 minutes expires invitations, moves overdue studies on, sends reminders and publishes studies after their window. Reacts to `escrow.funded` and `escrow.cancelled`.

## What to watch

- Worker log `job blindvalidation.advance_due failed`
- Log lines `refund waits for study` and `payment release waits for study`

## Member questions

**Is the lab paid only if our prediction was right?**
No. The lab is paid for a valid result that follows the agreed protocol before the deadline.

**Can we stop publication?**
No. Once opened, the study is published when both sides add a reading, or by itself after 14 days.

**Why can we not invite this lab?**
A lab may not be connected to your team, share a group or co-authors with it, or be blocked.

**What if the lab does not answer?**
After 14 days the invitation ends and you can ask another lab. The same lab cannot be asked twice.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `blindvalidation.advance_due`.
- Money already in escrow is handled by escrow; while this module is off, deadlines do not advance, so finish or cancel open studies first.

## Export and deletion

- Export holds the member's studies; `delete_user_data` handles account deletion. Published records are public to members.
- The member's data download includes this feature's records even while it is off.

## Limits

- Lab has 14 days to answer; result due 60 days after agreement by default (up to 730). Agora does not check a lab's accreditation or the quality of the work.
