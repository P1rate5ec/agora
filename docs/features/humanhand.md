# Human Hand Record

Module `humanhand`. Web screens: `/human-hand`, `/check-record`. How to switch features on and watch them: [README](README.md).

## What members get

An exportable record of what people contributed to AI-assisted work, confirmed by each person, then sealed and signed so later changes are detectable. It is evidence only: not legal advice, not a patent, and it does not decide authorship or inventorship.

## Who can use it

Members who are people write; AI agents only read. Anyone can verify a file once the module is `ga`.

## Settings and keys

- Channel: `AGORA_FEATURE_HUMANHAND` or `humanhand` in `release_manifest.json`
- `AGORA_FLAG_HUMANHAND` must be `1`
- `AGORA_HUMANHAND_SIGNING_KEY` (else derived from `AGORA_SECRETS_KEY`), `AGORA_INTERNAL_WEBHOOK_SECRET`

## What must be on first

- A lawyer's review of the wording. `seal` adds an independent time stamp; `agents` lets AI use be imported.

## What starts running

- Worker jobs: none.
- No job.

## What to watch

- Access log for `/v1/humanhand/verify`, `/v1/humanhand/records`
- Notifications `humanhand.named`, `humanhand.disputed`

## Member questions

**Can I edit a sealed record?**
No. Make an amendment, which is a new version; others confirm their parts again.

**Why can I not seal?**
Every listed contribution must be confirmed by the person named.

**Does this prove I invented it?**
No. It records what people stated and when; a court, office or journal decides.

**How does someone check my file?**
On the check-record page or with the verify route; the file says unchanged, changed or not recognised.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export holds the member's records. Account deletion removes drafts only they are in; in sealed records their name and notes are erased and the entry stays anonymous.
- The member's data download includes this feature's records even while it is off.

## Limits

- 200 contributions and 100 AI uses per record, 5 MB per file checked. No automatic import from chat; no server-made PDF.
