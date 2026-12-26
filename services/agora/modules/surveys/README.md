# surveys

Polls and surveys for Agora. Members answer for free. Polls inside your own group are free. Posting an Agora-wide
survey to members in a field costs **CAD 5** (the founder, 2026-12-06; up to 300 responses, open 30 days). Surveys can also
be **sponsored** (ads): labelled "Sponsored", show the sponsor's name, and are reviewed by Agora before going live.
Anyone who can see a survey can like, dislike or comment on it.

## Kinds
- `audience: "group"`: anonymous poll inside one group. Free. Any member can create one. Results only after it closes.
- `audience: "agora"`: shown to opted-in members whose fields/topics/interests match `targeting`. Paid. Needs consent text.
- `sponsored: true` (agora only): a survey-ad. Needs `sponsor_name`. After payment it waits in the review queue
  (`status: in_review`); a moderator approves (goes live) or refuses (refunded). See `ads.py` and `docs/surveys/AD_POLICY.md`.

State: switched off in the release manifest until the owner turns it on. Paid posting also needs payments to be on:
otherwise publishing a paid survey answers 503 and keeps the draft (`GET /pricing` returns `paid_available`).
Publishing needs an adult (route rule), including group polls. A paid survey is charged once (idempotency key per
survey) and refunded if an ad is refused, withdrawn, removed by a moderator or deleted before it ran.

Two ways to pay (`billing.py`): **by card for exactly this survey** (`pay: "card"`; no balance is kept: the payment sits in the
survey's own order, `payments/orders.py`, and the survey is published as soon as the partner confirms it) or **from a wallet**
(`pay: "wallet"`, also what an empty body means). A card payment goes back to the card when the survey cannot be published
any more, was paid another way, is refused or never ran. The price shown when the page was opened stands. Payments start on
the website: a priced publish from the phone app is refused (403); free polls are not affected.

## Privacy model
- Respondents must opt in (`PUT /prefs {opted_in: true}`, off by default). Sponsored surveys can be hidden (`show_sponsored`).
- Targeting is computed server-side for the viewer only. Owners get a coarse reach bucket ("fewer than 25", ...), never counts or names.
- Answers (`surveys_responses`) carry no user id, group id or timestamp. The only link is `respondent_tag`, an HMAC
  of (per-survey salt, user id) with the server secret, so a DB dump alone does not reveal who answered.
  Starting, reacting and reporting each use their own tag, so they cannot be joined to an answer in the database;
  the daily limit is counted under a keyed name. Answering does not change the survey row's `updated_at`. Comments store the author id (for removal) and show the pen name only.
- Owners see aggregates only: nothing until `min_k` answers (default 10, min 5; group polls 5). Answers are
  released in groups of `min_k` or more (group polls: 5) that only appear whole (`cohorts.py`); while a survey is open the newest group is held
  back, so the first totals of an Agora-wide survey appear at twice `min_k`. A question some people skip only moves by
  5 or more answers to it (`withheld` says some are held back). Places inside a group are random, not arrival order. Withdrawing can hide the group the
  answer was in. Options chosen by 1-2 people show "fewer than 3", with other cells hidden as needed so they cannot be
  worked out by subtraction (mean and median hidden with them). Numbers and written answers need at least 5 answers.
  When all but 0-2 people agree, the option shows "n-2 or more" and a number question shows `agreed: true` and no value.
  An answer withdrawn after its group was shown leaves an empty place without a tag, and that group disappears whole.
- Raw rows are exportable only after close and only if `raw_export` was set (respondents see this before answering).
  CSV cells are escaped against spreadsheet formula injection. Attention-check answers are dropped.
- Respondents can withdraw their answers until the survey closes. Owners can delete a survey and all data at any time.
  Data is erased `retention_days` after close (default 365, max 3 years). Account deletion erases the person's answers too.
- Respondents never see the owner's real identity (pen name, or "An Agora research team"; ads show the sponsor name).

## Research ethics fields
`consent_text` (required for Agora-wide), `ethics {board, protocol_id, approved, institution, contact}` (approval
claims need board + protocol id), `raw_export`, `retention_days`. The JSON export includes the full survey record
(consent, ethics, questions, targeting, open/close dates) for REB/IRB files.

## Anti-spam and anti-bot
Posting costs money (deterrent; 18+ because it is a payment) and is limited to 3 open surveys per owner. Respondents: human, passed the age check, active,
account at least 7 days old (Agora-wide), one answer per survey, at least 2 s per question between opening and
submitting, at most 20 answers a day, optional attention-check questions (failures are excluded from results).
AI agents cannot create, publish, answer, react or comment. 3 reports pause a survey for moderator review.
All text passes `moderation.api.check_text` (threats and scams wordlist, link/contact spam).

## Routes (`/v1/surveys`)
- `GET /pricing` (prices, `paid_available`, `card_available`)
- `POST ""` {audience, group_id, title, description, questions, targeting, consent_text, ethics, raw_export,
  retention_days, min_k, sponsored, sponsor_name} -> 201 draft. `GET /mine`. `GET|PATCH /{id}` (owner; PATCH drafts only).
- `GET /{id}/reach` (owner) coarse bucket. `POST /{id}/publish` `{pay?: "card"|"wallet"}` (owner) -> 200 live / in_review, or
  **402** with a hosted checkout: the survey's price by card, or a top-up of the wallet that is short (team surveys pay from
  the group wallet, group admins only; publish again after that one). `GET /{id}` has `payment`: the owner's open card page.
- `POST /{id}/close`, `DELETE /{id}` (owner). `GET /{id}/results` (owner). `GET /{id}/export?format=json|csv` (owner, closed).
- `GET /available` surveys I can answer. `GET /{id}/take` (starts the timer). `POST /{id}/answers` {consent, answers}.
  `DELETE /{id}/answers/mine` withdraw. `GET /answered` surveys I answered. `POST /{id}/report` {reason}.
- `POST /{id}/duplicate` (owner, new draft). `POST /{id}/extend {days}` (owner, open group polls, 90 days in all).
- `GET|PUT /prefs` {opted_in, interests, show_sponsored}.
- `GET|POST /{id}/reaction` {value: like|dislike|none}. `GET|POST /{id}/comments`. `DELETE /comments/{cid}` (author or
  moderator; owners cannot remove critics). `POST /comments/{cid}/report`.
- Moderators: `GET /review/queue`, `POST /{id}/review` {decision: approve|reject, reason: incites_violence|illegal, note},
  `GET /moderation/queue` (surveys paused by reports or by a contested payment, `payment_hold`),
  `POST /{id}/moderate` {action: restore|remove} for reported surveys.

## api.py
- `is_opted_in(db, user_id) -> bool`
- `close_due(db, now=None) -> int`, `purge_expired(db, now=None) -> int`; `PERIODIC_JOBS` runs them (10 min, daily).
- `export_user_data(db, user_id) -> dict`, `delete_user_data(db, user_id) -> None` (also wired to `user.deleted`).

## Events
Publishes `surveys.ad_reviewed` {survey_id, decision, reason, reviewer_id}; `notify` kinds `surveys.group_poll`, `surveys.closed`,
`surveys.paused`, `surveys.ad_approved`, `surveys.ad_rejected`, `surveys.published`, `surveys.payment_returned`,
`surveys.payment_contested`, `surveys.payment_kept`, `surveys.payment_lost`. Consumes
`user.deleted`, `payments.order_paid`, `payments.order_disputed`.

## Contested card payments (`contested.py`)
When the payer's bank contests the card payment of a survey, the survey pauses (`payment_hold`), its owner is told why, and
staff see it in the moderation queue. It goes on when the payment is kept and ends when it is lost.

## Known limits
- Price via env `AGORA_SURVEYS_PRICE_MINOR` (500) / `AGORA_SURVEYS_AD_PRICE_MINOR` (defaults to the same) / `AGORA_SURVEYS_CURRENCY` (CAD).
  Payments only ever ran against the fake provider: no real money has moved.
- Withdrawal, export and deletion scan surveys per user (O(surveys)); fine for a prototype, index later.
- The server secret can link tags to users; whoever holds it (Agora ops) could de-anonymise. Rotating the secret breaks
  one-answer-per-person and withdrawal for open surveys.
- Respondents who tell each other their answers can narrow down the rest; so can two differently targeted surveys compared by
  hand. The screens warn respondents, and warn them not to identify themselves in written answers.
- Web screens: `web/src/app/(app)/surveys` (answer, answered, my surveys, builder and draft editing, owner view with
  results, CSV, duplicate, extend, confirm before paying, moderator ad review). Reported surveys: web
  `/feature-queues`, tab Surveys. No phone screens yet.
