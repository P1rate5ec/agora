# Outside Testers

Module `outsidetesters`. Web screens: `/outside-testers`. How to switch features on and watch them: [README](README.md).

## What members get

Verified independent specialists try to fault a team's AI system in a sealed room, and findings are sealed, answered within a set time and optionally paid. It is correctness testing only, with excluded domains.

## Who can use it

Adults who are people; AI agents cannot read findings.

## Settings and keys

- Channel: `AGORA_FEATURE_OUTSIDETESTERS` or `outsidetesters` in `release_manifest.json`
- `AGORA_FLAG_OUTSIDE_TESTERS` must be `1`

## What must be on first

- The manifest keeps it off unless these are on: `neutralground`, `seal`.
- `neutralground` and `seal` (required by the manifest); bounties need `escrow` and the payment gate
- A lawyer's review of bounties, coordinated disclosure and tester agreements

## What starts running

- Worker jobs: `outsidetesters.advance_due` (every 15 minutes)
- A job every 15 minutes sends reminders, expires sessions and unanswered requests.

## What to watch

- Log lines `sealed room failed`, `bounty agreement not created for finding`, `arbiter not nominated`
- Worker log `job outsidetesters.advance_due failed`

## Member questions

**Can I test a hosted model?**
No. The room has no network; only self-contained programs up to 480 kB.

**When does my finding become public?**
The date is fixed when you send it in; silence does not move it.

**Was my finding a duplicate?**
Testers are not told automatically; the owner answers and you can go to the arbiter once.

**What does "practice" mean?**
The room is a stand-in; nothing there counts.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `outsidetesters.advance_due`.

## Export and deletion

- Export holds programmes and findings. Account deletion keeps accepted findings with the tester anonymised and erases the rest.
- The member's data download includes this feature's records even while it is off.

## Limits

- Sessions of 2 hours and 100 questions. The hazard word screen is a backstop, not a classifier. A badge is not a certificate.
