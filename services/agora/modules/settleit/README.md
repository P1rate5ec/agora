# settleit: Settle It (a disagreement becomes one test agreed before anyone sees the result)

Two adults write what they claim, predict and would change their mind over, agree one test, sign the exact version, choose who
runs it, record what happened with evidence, and each acknowledge or contest it. No winner is declared beyond the pre-agreed
criteria. No betting, scoreboards or rankings. Not legal advice and not arbitration. Release channel: `off`.

## States
`invited -> negotiating -> sealed -> lab_pending -> running -> resulted`; ends: `declined | withdrawn | expired | cancelled`.
A party as runner skips `lab_pending`.

## Rules
- Every change is by a human aged 18+ (agents never claim, sign, approve, run, answer or publish). Outsiders get 404.
- Invitations: the same refusal for unknown, agent, inactive, under-18 and blocked people; 10 a day; no duplicate open one; three open
  with one person at most; none for 30 days after they declined.
- A claim (claim, prediction, what would change my mind) stays hidden from the other side until both are complete. Editing a
  shown claim marks it "revised" and clears the signatures. `proposed_test.agreement` is a fingerprint of the test and both
  claims; sent back with the signature, a change in between answers 409 (screens always send it). Sealing needs both signatures on the current version and records
  a SHA-256 of test plus claims (timestamped by `seal` when that module is on).
- A block or closed account between the two freezes the dispute; either can still withdraw.
- Withdrawing is one-sided before the run. A running test stops only if both agree (or it is overdue, or frozen).
- Silence: invitation 14 days, negotiating and sealed 30 days lapse to `expired`; an unanswered runner request (14 days)
  returns to `sealed`; a run is overdue after 90 days (parties may drop it or release the runner; nothing is automatic).
- Runner: one of the two (both agree, no fee), or a third person both approve, who must accept. Third persons are checked for
  blocks, connections, shared groups and shared co-authors with either side (again at acceptance). The asker is told only their
  own ties; the other side's ties appear as "could not be confirmed as independent".
- Someone one side knows (`circle.py`): with private profiles a search finds nobody, so each side can also ask a person from their
  own connections and groups (`from_circle`). The other side is told that the proposer knows them; the proposer is never told
  about the other side's ties. The other side turns the person down, or agrees and, when they know them too, says so
  (`know_them`). Blocks and shared papers still rule a person out, and the record says who knew the runner (`runner_known_to`).
- Optional fee (third person only; needs `escrow` running): a **draft** deal on acceptance, proposer pays. Agora holds no money.
- Result: only the runner; needs notes, an http(s) link or a data-file fingerprint. 14 days to acknowledge or contest (with a
  reason); silence shows as `no_answer`, never as agreement. One short response each.
- Publication (`AGORA_FLAG_SETTLEIT_PUBLISH=1`, default off, legal review first): both consent after the result; any change to
  the record clears both consents; pen names or "Party A/B"; signed-in viewers only; blocked viewers get 404.
- Anyone who can see a record can report it. Staff see reported published records (never who reported) and may take one down
  for good; the two people keep it. Unpublished records reach staff only as the report text in the moderation queue.

## Routes (`/v1/settleit`)
`POST /disputes`, `GET /disputes?limit&offset`, `GET /disputes/{id}`; `POST /disputes/{id}/respond|withdraw|keep-running`;
`PUT /disputes/{id}/claim`; `POST /disputes/{id}/tests`; `POST|DELETE /disputes/{id}/sign`;
`GET /disputes/{id}/lab-candidates?q=`, `GET /disputes/{id}/lab-circle?q=` (one's own circle only);
`POST /disputes/{id}/lab {lab_user_id, amount_minor?, from_circle?}`, `/lab/approve {know_them}`, `/lab/reject`, `/lab/answer`, `/lab/step-down`;
`POST /disputes/{id}/result`, `/result/answer`, `/responses`; `PUT /disputes/{id}/publish`; `GET /public/{id}`; `POST /reports/{id} {details}`;
staff: `GET /moderation/reported`, `POST /moderation/{id} {action: take_down|keep, reason}` (audited).
Every dispute answer carries `you`, `names`, `turn`, `waiting_on` and `actions` (what this viewer can do now), so screens
do not work out the rules themselves.

## api.py
`conflict_reasons`, `dispute_summary` (no access check), `expire_due` (hourly job `settleit.expire_due`),
`export_user_data`, `delete_user_data`.

## Events and account deletion
Publishes `settleit.created|sealed|resulted`; consumes `user.deleted`: their words are blanked (a resulted record keeps the
test and result), ids pseudonymised, open disputes cancelled; a deleted third-party runner returns the dispute to `sealed`.
