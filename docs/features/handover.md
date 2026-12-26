# Unfinished Business

Module `handover`. Web screens: `/unfinished-business`. How to switch features on and watch them: [README](README.md).

## What members get

Someone leaving a group can answer six questions that become a handover note they edit and file, and a group can list a stalled project for someone else to finish on agreed credit terms. Only the author can read their answers until they file.

## Who can use it

Members who are people; listing, matching and terms are for adults.

## Settings and keys

- Channel: `AGORA_FEATURE_HANDOVER` or `handover` in `release_manifest.json`
- No key. AI follow-ups need `agents` and the person's permission for that handover.

## What must be on first

- Nothing is required. With `ledger` on, agreements are copied to the contribution ledger.

## What starts running

- Worker jobs: none.
- No job. A member leaving a group starts a handover and notifies them (`handover.interview`).

## What to watch

- Notifications `handover.interview`, `handover.offer`, `handover.terms`
- Access log for `/v1/handover/*`; AI problems appear as `agents` failures and fall back to a plain draft

## Member questions

**Who can read my answers?**
Only you. The group sees only the text you file.

**Do I have to do it?**
No. You can skip any question, and nothing is filed without your step.

**Can I take a filed note back?**
Yes, you or a group admin can take it out of the group.

**Who sees our stalled project?**
Matched people only, unless you also put it on the board, which shows an anonymous teaser.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- Members leaving a group while it is off get no handover later.

## Export and deletion

- Export holds answers, drafts and offers. Account deletion removes them; a filed document stays with the group without the name.
- The member's data download includes this feature's records even while it is off.

## Limits

- Matching reaches 5 people per press, 5 presses a day, 15 per listing. The right to share a project is the lister's word; unfinished handovers do not expire.
