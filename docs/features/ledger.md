# Contribution ledger

Module `ledger`. Web screens: `/ledger`. How to switch features on and watch them: [README](README.md).

## What members get

A group records who did what, checked by the other members and exportable as CRediT, and can write a plain-language collaboration agreement that every member signs. Neither is legal advice and the agreement may not be a binding contract.

## Who can use it

Group members; proposing and signing agreements is for adults who are people.

## Settings and keys

- Channel: `AGORA_FEATURE_LEDGER` or `ledger` in `release_manifest.json`
- No key.

## What must be on first

- Nothing is required. `seal` seals agreements that everyone signed.

## What starts running

- Worker jobs: none.
- No job.

## What to watch

- Notifications `ledger.contribution_disputed`, `ledger.contribution_corrected`
- Access log for `/v1/ledger/*`

## Member questions

**Can I delete an entry?**
No. Correct it or take it back; both stay visible and stop counting.

**Why is our agreement still a draft?**
It is in force only when everyone listed has signed the same text; someone leaving sends it back to draft.

**Is it a contract?**
It may not be. The text says so.

**Can I see it after leaving the group?**
The versions you signed, yes.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export holds entries and agreements. Account deletion empties the person's text, links and file fingerprints and shows "Former member".
- The member's data download includes this feature's records even while it is off.

## Limits

- Entries are never edited. Over-long text is refused, never cut. An archived group is read-only.
