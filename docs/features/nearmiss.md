# Near-Miss Exchange

Module `nearmiss`. Web screens: `/near-miss`. How to switch features on and watch them: [README](README.md).

## What members get

Teams share their AI agents' failures as tests that other teams can run, with names and details removed and the source hidden. Others only ever see the test, never the story.

## Who can use it

Group members; sharing is for group admins unless they open it to all members.

## Settings and keys

- Channel: `AGORA_FEATURE_NEARMISS` or `nearmiss` in `release_manifest.json`
- No key.
- `AGORA_NEARMISS_MIN_TEAMS` (3), `AGORA_NEARMISS_MIN_CONTRIBUTIONS` (1), `AGORA_NEARMISS_RELEASE_DELAY_HOURS` (24), `AGORA_NEARMISS_REQUIRE_VERIFIED`

## What must be on first

- Enough contributing teams: a pool opens only with 3 teams and 3 people. There is no curated seed set.

## What starts running

- Worker jobs: `nearmiss.release_due` (every hour)
- An hourly job releases waiting tests in batches.

## What to watch

- `GET /v1/nearmiss/admin/stats` (counts)
- Worker log `job nearmiss.release_due failed`; reported tests in moderation

## Member questions

**Can others tell it was us?**
Names, links, addresses and ids are removed and you see the exact text first, but writing style or a rare detail can identify a team, especially in small circles.

**Why are the tests locked?**
Your team has to share at least one before seeing circle and all-team tests.

**Why has our test not appeared?**
It waits at least 24 hours and for enough contributing teams.

**Can we take it back?**
The filer or a group admin can withdraw it. Tests stay when a group merely leaves.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `nearmiss.release_due`.

## Export and deletion

- Export holds what the member filed. Account deletion is handled by `delete_user_data`; released tests stay without a name.
- The member's data download includes this feature's records even while it is off.

## Limits

- Pattern-based scrubbing cannot know every name or secret.
