# Rulebooks

Module `rulebooks`. Web screens: `/rulebooks`. How to switch features on and watch them: [README](README.md).

## What members get

A group votes on default ownership shares for what its members make, and new titles start from them. It is an agreement between members, not law, and cannot override a university, employer or funder.

## Who can use it

Group members propose and vote; admins record acknowledgements.

## Settings and keys

- Channel: `AGORA_FEATURE_RULEBOOKS` or `rulebooks` in `release_manifest.json`
- `AGORA_FLAG_RULEBOOKS` must be `1`

## What must be on first

- A lawyer's review of the template texts
- `ipregistry` with titles (`AGORA_FLAG_IP_TITLES`) to apply defaults; `ledger` for shares by contribution (else equal shares). Voting uses `governance`.

## What starts running

- Worker jobs: none.
- No job. Reacts to votes closing, titles created and members joining or leaving.

## What to watch

- Log line `governance.api.register_action missing; rulebook votes disabled`
- Disputes opened in governance after objections

## Member questions

**Why are the shares equal?**
No project was chosen, nothing was counted, or the ledger is off; the preview says which.

**I disagree with my share.**
Object on the title within the window (14 days by default), which opens a dispute.

**What happens to my share when I leave?**
Existing titles do not change; the exit rule decides future ones.

**Is this legally binding?**
No.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export holds proposals and objections. Account deletion removes the person from future defaults.
- The member's data download includes this feature's records even while it is off.

## Limits

- One open vote per group; 1 to 90 days to object. Acknowledgements are not checked.
