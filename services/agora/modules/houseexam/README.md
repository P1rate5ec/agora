# houseexam: House Exam

A group turns its own past work into a private test. When a new AI model comes out it sits the test, and the group learns
from its own evidence whether to switch. Works for a single team. Screen: `/house-exam`.

## Flow
1. **Exam** (`POST /exams`, any member): a title, a per-exam marker string (`canary`), a per-group key reference and the
   list of models the group's admins allow to see the questions. Outside development that list starts empty.
2. **Questions**: written by hand (`/items`), kept from a message (`/keep`, approved at once), or drafted by AI from
   material the member selected (`/draft`, through the agents gateway; needs the member's AI opt-in, the group's AI policy
   and an approved built-in model). Kinds: `exact`, `numeric` (tolerance, optionally relative), `rubric` (graded by a
   person, or by AI when the run allows it). Every draft waits for a human (`/review`). Editing makes a new version;
   retiring keeps the old results readable.
3. **Runs** (`POST /runs`): the model must be approved by an admin AND ticked again by the person who starts it. The run is
   queued and the worker asks one question at a time (`runs.py`), with retries, cancel, resume and a plain reason when it
   stops. Test runners finish at once. Only the exam version the run started with counts.
4. **Marking** (`grading.py`): exact and numeric are plain rules, shared with `infra/exam-runner`. AI marking must answer
   one clean `SCORE: x` line; anything else waits for a person, never a silent zero. A person's mark replaces an AI mark.
   When the AI is only over its short rate limit, the answer is kept and marked a minute later (`mark_later`), for up to
   a day; the model is not asked twice. `score` and `ci` are null until every answer has a mark.
   An answer that could not be fetched is not marked wrong.
5. **Compare** (`GET /compare`, `stats.py`): only questions both runs answered in the same version; mean difference with a
   bootstrap interval and a paired sign-flip test. `switch` / `do_not_switch` need at least 5 shared questions and a clear
   difference; otherwise `inconclusive` with a reason (`too_few_items` | `unclear`).

## Storage
`store.py`: `LocalEncryptedStore` (default): AES-256-GCM, key derived from `AGORA_HOUSEEXAM_MASTER_KEY` and the group's
`key_ref`. In production without that key every read and write answers 503. Server-side encryption, not end-to-end.
`GroupServerStore` (`"store": "group_server"`, needs a live workspace; `GET /storage/{group_id}` says whether it does):
items live in the group's workspace bucket through `workspaces.api`, encrypted BEFORE upload and bound to group and key.
Honest limit: Agora still holds the key, so this moves where the ciphertext lives, no more.

## Models (`providers.py`, `runners.py`, `outbound.py`)
- `builtin:fast|standard|deep`: `agents.api.ask_llm`, confidential (zero-retention service only).
- `endpoint:<id>`: a group's own model address, OpenAI or Anthropic style. The key is sealed with
  `core.crypto.seal_secret`, never returned, and erased when the address is removed. Calls go only to public HTTPS
  addresses on 443 or 8443: the name is resolved once, every address checked, the connection pinned to it, no redirects,
  1 MiB and 90 s limits, and errors never repeat what the server said.
- `group_server`: results from `infra/exam-runner`, for models inside the group's own network.
- `fake`: development and tests; refused in production.

## Routes (prefix `/v1/houseexam`, group members only; admin = group admin)
`GET|POST /exams`, `GET|PATCH|DELETE(admin) /exams/{id}`, `PUT /exams/{id}/providers` (admin), `GET /storage/{group_id}`;
`GET|POST /exams/{id}/items`, `POST .../keep`, `POST .../draft`, `POST .../items/{item}/review`, `POST .../items/{item}/retire`;
`GET|POST /exams/{id}/endpoints`, `POST .../endpoints/{eid}/check`, `DELETE .../endpoints/{eid}` (admin);
`GET|POST /exams/{id}/runs`, `GET .../runs/{rid}`, `GET .../runs/{rid}/answers`, `POST .../runs/{rid}/items/{item}/grade`,
`POST .../runs/{rid}/cancel|retry|confirm`, `GET .../compare?current=&candidate=`;
`POST .../runner-bundle` (one-time download, 14 days), `POST .../runner-results` (one upload per download, bound to the exact
questions by a digest that reads 0 and 0.0 as the same number, because browsers rewrite the file; exact and numeric are marked again when the answers are included).

## api.py
- `get_run`, `run_passes(db, run_id, threshold)`, `runs_for_group`: finished runs only. A run reported from a group's own
  server counts only after a second member confirmed it.
- `bootstrap_ci`, the runner classes, `clean_endpoint_url`, `endpoint_runner` (used by fieldverdict), `EndpointError`
- `run_due(db)` (job, every 60 s), `export_user_data`, `delete_user_data`

## Events and notifications
Publishes `houseexam.exam_created` {exam_id, group_id}, `houseexam.run_finished` {exam_id, run_id, group_id}. Consumes
`user.deleted` (authorship anonymised; exams belong to the group). Notifies `houseexam.run_finished`,
`houseexam.run_failed`, `houseexam.needs_grading` with {exam_id, run_id}.

## Limits
Model endpoints are tested with a mock transport, and in `web/e2e/models.live.mjs` over real TLS against a stand-in; never
against a commercial provider. AI marking of open answers is a hint; people own the marks. A
`canary_leak` flag means the model repeated the marker it was sent, not that the question is in anyone's training data.
