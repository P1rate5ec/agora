# Pro-Am Bridge

Module `proam`. Web screens: `/pro-am`. How to switch features on and watch them: [README](README.md).

## What members get

Researchers post what they need and exactly what to send back, and skilled amateurs offer, do it and get the promised credit. There are no rankings of people.

## Who can use it

Members who passed the age check (people only); paid requests need adults on both sides. Moderators review risky requests.

## Settings and keys

- Channel: `AGORA_FEATURE_PROAM` or `proam` in `release_manifest.json`
- No key.

## What must be on first

- Moderators for the "Requests" queue. `ledger` and `assists` record credit; paid requests only make a draft sandbox deal.

## What starts running

- Worker jobs: `proam.tick` (every hour)
- An hourly job expires requests, lapses unanswered offers and sends reminders.

## What to watch

- Staff tab "Requests" on /feature-queues (`GET /v1/proam/review-queue`)
- Worker log `job proam.tick failed`; log line `test payment draft not created`

## Member questions

**Why is my request held?**
It mentions hazards, people, protected species or similar. A moderator checks it.

**Why can I not put an address in?**
Only a coarse region is allowed. Photos can carry GPS data, so check them.

**Will I be paid?**
No money is charged or held here; a paid request only drafts a test deal.

**The researcher never looked at my data.**
After 30 days it is marked unreviewed and you get a record of having sent it.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `proam.tick`.

## Export and deletion

- Export holds profile, requests and submissions. Account deletion removes profile and unaccepted data; accepted data stays without a name.
- The member's data download includes this feature's records even while it is off.

## Limits

- 20 requests, 30 offers and 60 submissions a day. The safety check is a net, not a guarantee, and is not an ethics approval.
