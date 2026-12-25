# fieldverdict: Field Verdict

A ranking of AI models **per field**, from blind side-by-side votes by verified practitioners on private questions from
their own work. Screen: `/field-verdict`. Questions are never published and rotate out.

## How it works
- **Practitioners** (`service.verified_fields`): fields of the member's confirmed papers (`integrations.api.works_for`,
  without those only claimed) plus badges `field:<name>`. Only they add questions and judge in that field.
- **Questions**: encrypted (AES-GCM, `AGORA_FIELDVERDICT_MASTER_KEY`; production answers 503 without it), readable by their
  owner and the judges who draw them, retired after `AGORA_FIELDVERDICT_RETIRE_DAYS` (90) or by the owner, which erases
  the models' answers; deleting also erases the text. Two judges who say a question is unclear or names someone pause
  it. **Check questions** (`is_gold`) carry a clearly wrong answer to find careless judging.
- **Answers** (`collecting.py`): staff ask for a field, the worker collects. Only from active models marked
  `zero_retention` (its maker's terms: no training, no retention). The question and the
  model are checked again right before each call, so nothing goes out after an owner deletes it. A model that fails is named; nothing is made up.
- **Connections** (`runners.py`): `builtin:<tier>` (Agora's AI through the agents gateway), `endpoint` (the maker's own
  API, key sealed, through House Exam's guarded client), `fake` (never in production). Anything else is refused, so one
  maker's name never sits on another's answers. The question is untrusted text in the user message.
- **Blind votes** (`voting.py`): one open match-up per judge and field, the same after a refresh; random sides; a pair is
  shown to a judge once; `blind.py` hides names where an answer introduces itself. 60 votes and skips a day. Your own
  questions only with `include_own`, and those votes never count.
- **Conflicts**: makers the member declares, and e-mail domains (with subdomains) in `vendor_domains`. They bind at once,
  also for past votes and for questions the member wrote, and 90 days after the member withdraws one.
- **Ranking** (`rating.py`, `boards.py`): Bradley-Terry (ties are half), 95% intervals by resampling judges, a place range
  per model. A judge's votes weigh at most 50. Judges who fail enough reliable checks are left out. Shown from
  `AGORA_FIELDVERDICT_MIN_VOTERS` (30) judges; a model needs `AGORA_FIELDVERDICT_MIN_VOTES` (30) votes from 5 judges and a
  link to the other models. Stored and recomputed once a day, so no single vote can be read off it.

## Routes (`/v1/fieldverdict`)
`GET /me`, `GET /vendors`, `POST /conflicts`, `POST /conflicts/withdraw`, `POST /questions`, `GET /questions/mine`,
`POST /questions/{id}/retire`, `DELETE /questions/{id}`, `GET /fields/{field}/matchup`, `POST /matchups/{id}/vote`,
`POST /matchups/{id}/skip`; public: `GET /leaderboard`, `GET /leaderboard/{field}`; admin: `GET|POST /admin/models`,
`PATCH /admin/models/{id}`, `POST /admin/fields/{field}/collect`, `POST /admin/rotate`.

## api.py
`leaderboard`, `retire_due`, `collect_due` (job `verdict.collect_due`, 60 s, general worker), `refresh_boards` (job `verdict.refresh_boards`, hourly), `fit_bradley_terry`,
`export_user_data`, `delete_user_data` (questions erased; votes stay under a random name).

## Events and notifications
Publishes `fieldverdict.voted` {field}. Consumes `user.deleted`. Notifies `fieldverdict.question_paused` {question_id}.

## Limits
Makers' APIs are tested with a mock transport only. Style can still hint at a model. House Exam scores are not blended
in. Agora cannot verify a maker's retention terms: staff record them.
