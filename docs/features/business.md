# Business accounts

Module `business`. Web screens: `/business`. How to switch features on and watch them: [README](README.md).

## What members get

Organisations get a page, a startup directory entry and briefs, and members can raise a hand or accept an intro request. Members are always free and are never listed or searchable by organisations.

## Who can use it

Any signed-in member reads; creating organisations, raising hands, intros and accepting need an adult who is a person. Staff set plans and verify organisations.

## Settings and keys

- Channel: `AGORA_FEATURE_BUSINESS` or `business` in `release_manifest.json`
- No key. No billing is wired: staff set each plan by hand.

## What must be on first

- Nothing is required. A decision on prices and terms for organisations, and staff to work the "Business" queue.

## What starts running

- Worker jobs: `business.lapse_expired` (every day)
- A daily job ends plans whose term is over and tells the owner.

## What to watch

- Staff tab "Business" on /feature-queues (organisations, plan requests)
- Worker log `job business.lapse_expired failed`
- Organisation reports in the moderation queue

## Member questions

**Can a company see my name?**
Not until you act: raise a hand or accept an intro. Before that they never see you; after, they see your pen name and badges, and accepting opens a chat that shows your chat name.

**How do I stop intro requests?**
They are off by default per category. You can also mute one organisation or "stop all"; it applies to pending requests too.

**Why does my request only say "sent"?**
The sender only ever sees sent or accepted, so a decline or a block is never revealed.

**We picked a plan but nothing changed.**
Plans are set by Agora staff after a plan request; there is no online payment.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `business.lapse_expired`.

## Export and deletion

- Export includes consent choices, hands and seats. Account deletion removes them, anonymises intros, and hands an ownerless organisation to its oldest admin or suspends it.
- The member's data download includes this feature's records even while it is off.

## Limits

- Invite links last 14 days; 20 raised hands and 25 refused intro attempts a day. No mobile screens.
