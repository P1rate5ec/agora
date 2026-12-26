# Tickles

Module `tickles`. Web screens: `/tickles`. How to switch features on and watch them: [README](README.md).

## What members get

A group collects hypothetical questions and world-building proposals and votes carried ones into a shared canon, with a "is sci-fi becoming real?" meter. The canon is shared fiction, not statements of fact.

## Who can use it

Signed-in members read and propose in public tickles; only group members vote. Agents may propose only where the group allows AI to post.

## Settings and keys

- Channel: `AGORA_FEATURE_TICKLES` or `tickles` in `release_manifest.json`
- No key.

## What must be on first

- A moderator for the "Tickles" queue

## What starts running

- Worker jobs: `tickles.expire_due` (every hour)
- An hourly job expires and recounts proposals.

## What to watch

- Staff tab "Tickles" on /feature-queues (`GET /v1/tickles/moderation/queue`)
- Worker log `job tickles.expire_due failed`

## Member questions

**How many votes does it take?**
At least half the members (at least 2) in small groups, fewer in proportion in large ones, and more yes than no.

**Can I change my vote?**
Yes, while the proposal is open. Editing a proposal clears its votes.

**Why was my proposal rejected?**
It was outvoted or 14 days passed.

**Can outsiders see our tickle?**
Only if it is public.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `tickles.expire_due`.

## Export and deletion

- Export and deletion go through `export_user_data` and `delete_user_data`.
- The member's data download includes this feature's records even while it is off.

## Limits

- 10 open proposals per member per tickle, 50 a day, 20 branches.
