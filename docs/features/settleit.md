# Settle It

Module `settleit`. Web screens: `/settle-it`. How to switch features on and watch them: [README](README.md).

## What members get

Two people write what they claim and predict, agree one test, sign it, have it run and record the result with evidence. No winner is declared beyond the criteria agreed, and there is no betting.

## Who can use it

Adults who are people.

## Settings and keys

- Channel: `AGORA_FEATURE_SETTLEIT` or `settleit` in `release_manifest.json`
- `AGORA_FLAG_SETTLEIT_PUBLISH` (publication stays off unless `1`, after legal review)

## What must be on first

- Nothing is required. A fee for a third-party runner needs `escrow`; `seal` time-stamps the agreed test.

## What starts running

- Worker jobs: `settleit.expire_due` (every hour)
- An hourly job expires silent invitations, negotiations and runner requests.

## What to watch

- Staff tab "Settle It" on /feature-queues (reported published records)
- Log line `the deal of dispute %s stays open`; worker log `job settleit.expire_due failed`

## Member questions

**Who decides who won?**
Nobody. The record shows the agreed test, the result and each side's answer.

**Why can I not see their claim?**
It stays hidden until both claims are complete.

**Can I pull out?**
Yes before the run; a running test stops only if both agree.

**What if they never respond to the result?**
It shows "no answer", never agreement.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `settleit.expire_due`.

## Export and deletion

- Export holds disputes. Account deletion blanks the member's words and cancels open disputes.
- The member's data download includes this feature's records even while it is off.

## Limits

- 10 invitations a day, 3 open with one person; 14 days to answer a result.
