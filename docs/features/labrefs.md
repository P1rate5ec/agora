# Two-Way References

Module `labrefs`. Web screens: `/references`. How to switch features on and watch them: [README](README.md).

## What members get

Before joining a lab, a member can privately ask people who provably worked there, with everyone under a one-off name. There are no public ratings or totals about a lab.

## Who can use it

Members who are people, with accounts at least 7 days old and no connection to the lab.

## Settings and keys

- Channel: `AGORA_FEATURE_LABREFS` or `labrefs` in `release_manifest.json`
- `AGORA_FLAG_LABREFS` must be `1`; `AGORA_LABREFS_FREE_TEXT` = `1` additionally allows written messages
- `AGORA_INTEGRATIONS_LIVE` = `1` to check ORCID employment records (otherwise nothing is found that way)

## What must be on first

- A lawyer's review of both switches, and a moderator for reported conversations
- At least 3 verified former members of a lab before anyone there is asked

## What starts running

- Worker jobs: `labrefs.tick` (every hour), `labrefs.erase` (every hour, also while the feature is off)
- An hourly job passes on answers in delayed batches, rechecks evidence monthly and forgets old conversations.

## What to watch

- `GET /v1/labrefs/admin/threads` (reported only), `GET /v1/labrefs/admin/outcomes` (counts, small ones blurred)
- Worker log `job labrefs.tick failed`; notification `labrefs.update`

## Member questions

**Will the lab head know I asked?**
Nobody sees your name; answers come under one-off names. What you write could still identify you.

**Why has no one answered?**
People may decline silently, or too few former members are verified. You are not told which.

**Why is the answer slow?**
Answers are passed on in delayed rounds on purpose, to hide when someone replied.

**How do I stop being asked?**
Switch yourself off for that lab, or delete your affiliation.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `labrefs.tick`.

## Export and deletion

- Export holds the member's affiliations and conversations. Account deletion takes effect at once for them.
- The member's data download includes this feature's records even while it is off.

## Limits

- Up to 12 people are asked; once per lab per 90 days; conversations end 14 days after first being seen; forgotten 30 days later (180 if reported).
