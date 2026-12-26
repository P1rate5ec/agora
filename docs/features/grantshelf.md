# Grant Shelf

Module `grantshelf`. Web screens: `/grant-shelf`. How to switch features on and watch them: [README](README.md).

## What members get

Members lend real grant applications privately: encrypted on their device, view-only, watermarked, expiring and revocable. Borrowers search descriptions only and ask for one part at a time.

## Who can use it

Members who are people.

## Settings and keys

- Channel: `AGORA_FEATURE_GRANTSHELF` or `grantshelf` in `release_manifest.json`
- `AGORA_FLAG_GRANTSHELF` must be `1`, or every route answers 404 "feature not enabled"

## What must be on first

- The manifest keeps it off unless these are on: `vault`.
- `vault` (required by the manifest), which itself needs `seal`
- A lawyer's review of funders' confidentiality terms

## What starts running

- Worker jobs: `grantshelf.forget_expired_keys` (every hour)
- An hourly job erases the keys of loans that ran out.

## What to watch

- `GET /v1/grantshelf/stats` (admin, counts only)
- Notifications `grantshelf.request`, `grantshelf.approved`, `grantshelf.declined`, `grantshelf.ended`, `grantshelf.thanks`
- Worker log `job grantshelf.forget_expired_keys failed`

## Member questions

**Can the borrower copy it?**
View-only and a watermark discourage copying; they cannot prevent it.

**Does the lender know who I am?**
They see your pen name and the fields and career stage your profile shows them, never your account name.

**I blocked someone. Why do they still have my loan?**
Blocking has no visible effect here, so it cannot reveal who lent. End the loan on the shelf itself.

**Why was I not approved after my key changed?**
A recently changed key needs the lender to confirm it.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `grantshelf.forget_expired_keys`.

## Export and deletion

- Export holds applications, loans and logs. Account deletion removes applications, parts, loans and logs.
- The member's data download includes this feature's records even while it is off.

## Limits

- Loans 1 hour to 30 days; 5 loan requests, 40 new applications and 100 uploads a day; 100 MB of encrypted files per lender.
