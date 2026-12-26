# manyhands: Many Hands (one protocol, many labs, sealed data, authorship agreed first)

A proposer writes one exact protocol; labs (groups) run it and their results are pooled into one study.
**Not legal advice**: the authorship terms are a shared statement of intent, not a contract. Agora does not check
ethics approvals.

## Flow and rules
1. `POST /studies` draft (protocol, materials, `data_schema`, places `target_labs`, `min_labs` >= 2, `deadline`,
   `authorship_rule`, extra terms, `ethics_required`, optional own `group_id`). `PATCH` edits and `DELETE` removes a draft.
2. `POST .../freeze`: protocol, data format and terms are hashed and sealed. The terms text is stored and includes the
   protocol fingerprint. Nothing in the protocol can change afterwards.
3. `POST .../recruit` invites matched people; `POST .../decline`.
4. `POST .../join` {group_id, terms_hash, signed_name, ethics}: one lab per group, one lab per person, not a post
   discussion group, never a group the proposer is in. The same route lets a withdrawn lab sign again, or another
   member take over when the signer left the group. `POST .../ethics` updates the confirmation.
5. `POST .../submissions/check` validates rows; `POST .../submissions` seals them (once). Only the signer, while a
   member. `POST .../dropout` (signer or lab group admin).
6. Proposer: `close-signups` / `reopen-signups`, `deadline` (later only), `cancel`, `release`, `retry`.

**Release** needs at least `min_labs` returned, and either (every signed lab returned AND sign-ups are full or closed)
or the deadline passed. Short of labs at the deadline, data stays sealed: late data is accepted, the proposer may move
the deadline or cancel. Cancelled studies are never pooled. Release happens on request, on first look at the results,
or through `api.release_due` (worker job `manyhands.release_due`, which also sends due-soon and too-few-labs notices).

**Blinding**: before release only a lab's signer can read that lab's rows. The proposer sees statuses only. After
release, results go to the proposer and the labs whose data is in them.

**Authorship** follows the signed rule. Labs that returned by the deadline are authors through their signer; late
labs are pooled, marked and acknowledged; labs with the same name are told apart ("Name (2)").

**Follow-ups** that fail (timestamp seal, ledger credit, draft manuscript) are listed to the proposer in `problems`
and re-run by `POST .../retry`.

## Data format
`{"fields": {name: {type: number|integer|string|boolean|enum, required, help, min, max, max_length, values}}, "max_rows"}`.
`order` (stored automatically) keeps the fields as the proposer wrote them: Postgres does not keep object key order.
Up to 100 fields, 10,000 rows and 2 MB per lab. Errors come back as `{row, field, message}`.

## Reads
`GET /terms-template`, `/studies` (open, `limit`/`offset`), `/mine`, `/studies/{id}`, `.../labs`, `.../progress`,
`.../submissions/mine`, `.../results`. Drafts are invisible to others; blocked people and outsiders get 404.

## api.py
`study_summary(db, study_id)`, `release_due(db) -> int`, `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`.

## Events
Publishes `manyhands.frozen|lab_joined|submitted|released`. Consumes `user.deleted` (drafts deleted, running studies
cancelled, names removed, returned data kept without identity) and `group.member_left` (a lab needs a new signer).

## Screen
`web/src/components/collab/many-hands/` (route `/many-hands`).
Live walk: `web/e2e/collab/many-hands.live.mjs`.
