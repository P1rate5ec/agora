# Co-op Model

Module `coopmodel`. Web screens: `/co-op-model`. How to switch features on and watch them: [README](README.md).

## What members get

Research groups pool data under joint control, vote on training rounds and releases, and co-own the resulting model. It is an agreement between groups, not a legal entity; Agora holds no data, trains nothing and moves no money.

## Who can use it

One adult representative per member group acts and votes; group admins handle the data; other members see a summary.

## Settings and keys

- Channel: `AGORA_FEATURE_COOPMODEL` or `coopmodel` in `release_manifest.json`
- `AGORA_FLAG_COOPMODEL` must be `1`, or routes answer 404 "feature not enabled"
- In production the start check also refuses the flag unless `coopmodel` is listed in `AGORA_ALLOW_FAKE_PROVIDERS`

## What must be on first

- A lawyer's review of the agreement between groups
- A place to train: `workspaces`, `neutralground` or `ftlabs`. Without one no vote or round can be opened. Voting uses `governance`.

## What starts running

- Worker jobs: `coopmodel.finish_due` (every hour)
- An hourly job ends run-out notices and settles seats.

## What to watch

- Log lines `dataset hash not sealed`, `release not recorded in the IP registry`
- Worker log `job coopmodel.finish_due failed`

## Member questions

**Does Agora get our data?**
No. Only a name, description, fingerprint and record count.

**Why does our data not count yet?**
Another member group must check an entry first.

**Can we leave?**
Yes, by giving notice; your data is out at once. Released versions keep your share unless the rulebook says otherwise.

**Does Agora pay out revenue?**
No. It only produces a statement of who is owed what.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `coopmodel.finish_due`.

## Export and deletion

- Export holds the member's part. Account deletion is handled by `delete_user_data`; the co-op belongs to the groups.
- The member's data download includes this feature's records even while it is off.

## Limits

- A single-group co-op is marked as checked by nobody else. Deletion confirmations from other groups cannot be verified.
