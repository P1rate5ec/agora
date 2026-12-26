# Surveys

Module `surveys`. Web screens: `/surveys`. How to switch features on and watch them: [README](README.md).

## What members get

Members answer surveys for free and run free polls inside their groups; Agora-wide and sponsored surveys are paid and reviewed. Owners only ever see grouped totals.

## Who can use it

Any member answers (opt-in for Agora-wide); publishing needs an adult; agents cannot answer or publish.

## Settings and keys

- Channel: `AGORA_FEATURE_SURVEYS` or `surveys` in `release_manifest.json`
- `AGORA_SECRETS_KEY` (ties answers without naming people), `AGORA_INTERNAL_WEBHOOK_SECRET`
- `AGORA_SURVEYS_PRICE_MINOR`, `AGORA_SURVEYS_AD_PRICE_MINOR`, `AGORA_SURVEYS_CURRENCY`

## What must be on first

- Paid surveys need `payments` and the payment gate; otherwise publishing one answers 503 and keeps the draft
- A moderator for sponsored and reported surveys

## What starts running

- Worker jobs: `surveys.close_due` (every 10 minutes), `surveys.purge_expired` (every day)
- A job every 10 minutes closes surveys; a daily job erases data past its retention.

## What to watch

- Staff tab "Surveys" on /feature-queues (ad review, reported surveys)
- Worker log `job surveys.close_due failed`, `job surveys.purge_expired failed`; log line `refund not recorded for a deleted account`
- Notifications `surveys.paused`, `surveys.published`, `surveys.payment_returned`

## Member questions

**Can the author see my answers?**
No. Only totals, released once enough people have answered, with small counts hidden.

**Can I take my answer back?**
Yes, until the survey closes.

**Why no results yet?**
At least 10 answers (5 for group polls) are needed, and the newest batch is held back.

**Why do I see no surveys?**
You have to opt in for Agora-wide ones.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `surveys.close_due`, `surveys.purge_expired`.
- Surveys stay open in the database but are not closed or purged until it is on again; paid ones in flight need a manual look.

## Export and deletion

- Export covers surveys owned and settings. Account deletion erases the person's answers too.
- The member's data download includes this feature's records even while it is off.

## Limits

- 3 open surveys per owner, 20 answers a day, data kept 365 days by default (3 years at most). No phone screens.
