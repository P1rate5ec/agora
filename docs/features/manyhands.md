# Many Hands

Module `manyhands`. Web screens: `/many-hands`. How to switch features on and watch them: [README](README.md).

## What members get

One exact protocol is frozen, several labs run it, and their sealed results are pooled into one study with authorship terms agreed first. The terms are a statement of intent, not a contract.

## Who can use it

Members who are people; each lab is a group, signed by one member.

## Settings and keys

- Channel: `AGORA_FEATURE_MANYHANDS` or `manyhands` in `release_manifest.json`
- No key.

## What must be on first

- Nothing is required. `seal`, `ledger` and `publishing` add timestamps, credit and a manuscript draft; failures are listed to the proposer and can be retried. Agora does not check ethics approvals.

## What starts running

- Worker jobs: `manyhands.release_due` (every 15 minutes)
- A job every 15 minutes releases studies that are complete and sends due-soon and too-few-labs notices.

## What to watch

- Worker log `job manyhands.release_due failed`
- Log lines `release check for study %s failed`, `seal of %s failed`, `ledger credit for study %s not logged`, `manuscript draft for study %s failed`

## Member questions

**Who can see our data before release?**
Only your lab's signer. The proposer sees statuses only.

**The deadline passed and nothing was released.**
Fewer labs than the minimum returned; the data stays sealed until the proposer moves the deadline or cancels.

**Can the protocol change?**
Not after it is frozen.

**Who is an author?**
The rule you signed: labs that returned by the deadline; late labs are pooled and acknowledged.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `manyhands.release_due`.

## Export and deletion

- Export holds the member's studies and submissions. Account deletion deletes drafts, cancels running studies they proposed, and keeps returned data without identity.
- The member's data download includes this feature's records even while it is off.

## Limits

- At least 2 labs; 100 fields, 10,000 rows and 2 MB per lab.
