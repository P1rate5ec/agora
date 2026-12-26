# Clean Title

Module `cleantitle`. Web screens: `/clean-title`. How to switch features on and watch them: [README](README.md).

## What members get

A member checks whether a registered item can be used for research, commercial use or redistribution, going by the licences of everything it declared it was built from. It reports what was declared; it cannot find undeclared sources and is not legal advice.

## Who can use it

Members who can open the item; attaching a report to a deal needs an adult party to that deal.

## Settings and keys

- Channel: `AGORA_FEATURE_CLEANTITLE` or `cleantitle` in `release_manifest.json`
- `AGORA_FLAG_CLEANTITLE` must be `1`, or the routes answer 404 even when the module is on

## What must be on first

- `ipregistry` (it reads the title and provenance from there). `seal` adds a time stamp; `escrow` only for attaching to deals.

## What starts running

- Worker jobs: none.
- No job. A report remembers what it was based on and shows "out of date" when that changes.

## What to watch

- Access log for `/v1/cleantitle/check` (429 is the hourly limit)

## Member questions

**It says clean. Am I safe to use it?**
Clean means nothing was found in what was declared. It does not check that the declarations are true or decide ownership.

**Why is a source shown as private?**
You cannot open that item, so its name and id are hidden.

**Why did my old report change?**
The report itself never changes; it is marked out of date when terms, sources or disputes change. Run a new check.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export lists the member's reports. Account deletion removes them; reports attached to a deal stay for the other side without the requester.
- The member's data download includes this feature's records even while it is off.

## Limits

- 60 checks an hour, 8 levels deep, at most 500 items.
