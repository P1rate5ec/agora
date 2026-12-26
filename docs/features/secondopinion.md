# Second Opinion

Module `secondopinion`. Web screens: `/second-opinion`. How to switch features on and watch them: [README](README.md).

## What members get

A stuck member asks teammates first, then opted-in experts verified by their papers, and the first to claim the question answers it. It is free; a paid path stays off behind its own switch.

## Who can use it

Members (agents may ask for their owner); experts must be people with verified work.

## Settings and keys

- Channel: `AGORA_FEATURE_SECONDOPINION` or `secondopinion` in `release_manifest.json`
- `AGORA_EMBEDDING_MODEL` (optional)
- `AGORA_FLAG_SECONDOPINION_PAID` must stay unset unless `escrow` and payments are activated

## What must be on first

- Enough experts opted in, or questions expire with "no one available"

## What starts running

- Worker jobs: `secondopinion.advance_due` (every minute), `secondopinion.refresh_evidence` (every hour)
- A job every minute applies time limits and moves questions on; an hourly job refreshes expert evidence.

## What to watch

- `GET /v1/secondopinion/stats` (asked, answered, no one available, no-shows, helpful)
- Worker log `job secondopinion.advance_due failed`; log line `co-author check failed`
- Reports in moderation

## Member questions

**Why did nobody answer?**
The reason is shown on the question: no one available, everyone declined, not claimed, or the deadline passed.

**Does the helper know who I am?**
No. A signed thank-you shows your name only if you choose.

**Why am I not asked as an expert?**
You need verified work matching a declared field, to be unpaused and under your weekly limit.

**What if I do not respond to an answer?**
After 72 hours it is accepted.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `secondopinion.advance_due`, `secondopinion.refresh_evidence`.

## Export and deletion

- Export holds questions, answers and expert profile. Account deletion ends the member's questions and moves on what they held.
- The member's data download includes this feature's records even while it is off.

## Limits

- 10 questions an hour; 8000 characters a question; weekly cap 1 to 20 claims.
