# Field Verdict

Module `fieldverdict`. Web screens: `/field-verdict`. How to switch features on and watch them: [README](README.md).

## What members get

Practitioners vote blind between two AI answers to private questions from their own field, and a public ranking of models per field is built from those votes. Questions are never published.

## Who can use it

Anyone reads the leaderboard; only members with verified papers or a field badge add questions and judge. Admins manage models.

## Settings and keys

- Channel: `AGORA_FEATURE_FIELDVERDICT` or `fieldverdict` in `release_manifest.json`
- `AGORA_FIELDVERDICT_MASTER_KEY` (required in production; encrypts questions)
- `AGORA_FIELDVERDICT_RETIRE_DAYS`, `AGORA_FIELDVERDICT_MIN_VOTERS`, `AGORA_FIELDVERDICT_MIN_VOTES` (defaults 90, 30, 30)
- `AGORA_INTERNAL_WEBHOOK_SECRET`

## What must be on first

- At least two models added by an admin and marked zero-retention (staff record the maker's terms)
- At least 30 judges in a field before a ranking is shown

## What starts running

- Worker jobs: `verdict.collect_due` (every minute), `verdict.refresh_boards` (every hour), `fieldverdict.retire_due` (every hour)
- A job every minute collects requested answers (this spends AI money), and two hourly jobs rebuild boards and retire questions.

## What to watch

- Staff tab "Verdicts" on /feature-queues (`GET /v1/fieldverdict/admin/models`)
- Log lines `model answer failed`, `field evidence unavailable`
- Worker log `job verdict.collect_due failed`; notification `fieldverdict.question_paused`

## Member questions

**Who can see my question?**
Only you and the judges who draw it. It retires after 90 days or when you retire it.

**Why can I not judge this field?**
Judging needs a confirmed paper or a badge in that field.

**Why is there no ranking yet?**
A field needs enough judges and votes before anything is shown.

**Do my votes on my own questions count?**
No.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `verdict.collect_due`, `verdict.refresh_boards`, `fieldverdict.retire_due`.

## Export and deletion

- Export holds questions and votes. Account deletion erases questions; votes stay under a random name.
- The member's data download includes this feature's records even while it is off.

## Limits

- 60 votes and skips a day, 10 questions a day. Model makers' connections are tested only against mocks; Agora cannot verify their retention terms.
