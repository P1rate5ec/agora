# score: Score (formerly "the Exam Room")

A model owner's group and a private-data owner's group meet on **Neutral Ground**. Only an agreed score sheet
comes out, both sign it, and the room is wiped. Cheap first version per locked-ideas: a plain third server,
open-weight models only, fixed score-sheet templates.

## Flow
1. `POST /score/proposals` by a human member of one party: metrics, **score-sheet schema** (1..12 numeric fields
   `{name, min, max, decimals<=3}`, each with at most 1,000,000 distinct values; no text fields exist), visibility
   (`parties` | `public`), optional price. An admin's proposal counts as their group's approval; a member's waits for one of
   their own admins. **The other group hears of it only then.** `max_bits` says how much one sheet could carry at worst.
2. An admin of the other group approves -> run caps checked, optional escrow draft (`price_minor > 0`: adults only, and
   refused when payments are off; it never silently opens unpaid), Neutral Ground session opened -> `open`.
   `/reject` declines or withdraws; unanswered proposals expire (`AGORA_SCORE_PROPOSAL_DAYS`, 30).
3. Each side lists its files (`/manifest`, name + SHA-256) and uploads them (`/inputs`, checked against the hash). The
   other side sees only "ready" or "not ready", never names, hashes or counts. The model side must include the program
   (`score.py`, `AGORA_SCORE_ENTRYPOINT`).
4. `/run` (an admin of either side, when both are ready): the `Scorer` makes the sheet. `GroundScorer`
   (`AGORA_NEUTRALGROUND_PROVIDER=container`, or `AGORA_SCORE_SCORER=ground`) runs `ground_job.py` in the session's sealed
   container: it runs `/in/a/score.py /in/b` (isolated Python; it may import the files next to it), reads one JSON object from its stdout, validates it **inside the
   container**, kills every other process there, empties `/out` and writes only `sheet.json`. The sheet is held as a 2-of-2
   export; admins sign its **hash** without seeing the numbers, which open for both groups at once when both have signed. `FakeScorer` (dev and tests only) makes
   numbers up.
5. `/sign` by an admin of each side (one person cannot act for both; the body's `sheet_sha256` binds the signature to
   the sheet that is held). On the second signature the sheet is read back, validated and hash-checked again,
   released (`GET /score/public/{id}` if public) and the room is wiped. A sheet that no longer matches is never shown
   (`failed`). `/wipe` ends it at any time and destroys an unreleased sheet; if the room cannot be destroyed yet it stays
   closed (`erasing: true`) and Neutral Ground's job tries again until it is.
- **Caps per pair of groups**, checked under a lock at approval and at every run: `AGORA_SCORE_MAX_RUNS_PER_PAIR` (3)
  sheets and `AGORA_SCORE_MAX_ATTEMPTS_PER_PAIR` (10) runs. A failed run still says *how* it failed, so it counts; it
  answers 409 and is saved.
- Approvals and runs of one pair take turns (`locking.lock_pair`, taken before any row lock). While a run works, other
  changes to that proposal answer 409 after 5 seconds.
- If the admin who agreed first has left (or cannot be in contact with the second), another admin of that group stands
  in when the room opens; not for a priced score, which is a deal with that person.
- A new file list drops files that were listed but never uploaded; uploaded ones stay until replaced under the same name.
- Signing, wiping or running out of time directly on Neutral Ground keeps Score in step (event handlers).

## Routes (`/v1/score`)
`GET /info`, `POST|GET /proposals`, `GET /proposals/{id}`, `POST /proposals/{id}/approve|reject|manifest|inputs|run|sign|wipe`,
`GET /public/{id}` (no auth; only released public sheets). Non-members get 404; every action needs a person.

## api.py
- `released_sheet(db, proposal_id) -> dict | None`, `validate_schema(schema)`, `validate_sheet(schema, sheet)` (pure)
- `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`, `expire_due(db)` (job), `close_for_group(db, group_id)`

## Events
Publishes `score.proposed`, `score.opened`, `score.sheet_rejected`, `score.released` {proposal_id, sheet_sha256,
visibility}, `score.wiped`. Consumes `user.deleted`, `group.archived`, `neutralground.wiped`,
`neutralground.export_released`. Notifies admins: `score.proposed|opened|ready|scored|released|closed`.

## Honest limits (what depends on the sealed environment)
"Neither side can see the other's model or data" rests on Neutral Ground's container on Agora's own host. Without
confidential-computing hardware the Agora operator can read staged inputs. Without a container provider Score is not
available outside dev (`GET /score/info`, 503).
Models that live only behind a paid API cannot enter. The `GroundScorer` runs real evaluation code in a container
(verified with real Docker, `tests/score/test_score_ground.py` with `AGORA_LIVE_DOCKER=1`); the scoring entrypoint
is standard-library Python only (python:3.12-alpine, no pip, no GPU), and one admin starts the run. Bounded precision and run caps reduce, but do not eliminate,
leakage of private data through scores. Payment is sandbox only; Agora never holds funds.

## Web
`web/src/app/(app)/score/` (list, new, `[id]`), components in `web/src/components/score/` and `trustchecks/`, client `web/src/lib/api/score.ts`.
`?with=group:<id>` fills in a private group that no list shows; it gives no access.
