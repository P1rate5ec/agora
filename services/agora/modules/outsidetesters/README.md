# outsidetesters: Outside Testers

Verified, independent specialists try to fault a team's AI system in a sealed room. Findings are sealed on submission,
answered by the owner within a set time, and paid from a bounty table when accepted (or unpaid). **Correctness testing
only**: `hazards.py` holds the exclusion policy, applied to programmes, questions, answers, findings and disputes; the
programme domains are a fixed safe list. The word screen is a backstop, not a classifier.

**Feature flag** `AGORA_FLAG_OUTSIDE_TESTERS` (default off): bounties, coordinated disclosure and tester agreements need
legal review. Every action needs an adult human; findings are never readable by AI agents.

## Flow
1. **Programme** by a human admin of the owner group, naming an **independent arbiter**. It opens only when the arbiter
   accepts. The owner can replace an arbiter only when there is none, or when a dispute is past its date. Whoever tests or
   sent in findings here cannot become the arbiter, and an arbiter who got a tie to the owner must step down.
2. **System under test**: the owner uploads a small program (`main.py`, up to 480 kB in all), called as
   `python main.py <question file> <answer file>`. It is kept sealed (server-encrypted); no route returns it.
3. **Testers** ask to join. Needed: papers in the field from a verified source (claimed papers do not count) or a badge,
   and no tie to the owner's side or the arbiter (connected, a shared or former group, co-authors). The owner approves;
   access can be ended with a reason, and testers can leave.
4. **Sealed room** (`room.py`, through `neutralground.api.sealed_job` only): sessions of 2 hours and 100 questions, each
   question one run with no network, one at a time. Agora keeps hashes of question and answer, so an answer attached to a finding is
   checked against what the room recorded.
5. **Findings** are seen by the tester and the owner group, and by the arbiter once disputed. A likely duplicate is
   flagged to the owner only; a tester is never told automatically that something was already found.
6. **Answer** (owner admin, never the person who sent the finding in): accept, reject with a reason, or duplicate of a named earlier finding.
7. **Arbiter**: the tester may go to the arbiter once, about a no, the severity, or no answer in time. A severity
   dispute can only keep or raise it.
8. **Public date**: fixed when the finding is sent in (`disclosure_days`); no action or silence moves it later. Then the
   title and severity of accepted and unsettled findings are public, and the tester may publish the details.

## The room's state (`GET /options`, `room`)
`real`: a real Neutral Ground provider. `practice`: the stand-in used in dev and tests; labelled, and never counted.
`unavailable`: production without a provider; sessions answer 503 and nothing is run. (With Neutral Ground or Seal off,
the release manifest switches the whole module off.) A room that fails while running answers 503 and counts nothing.
Only self-contained programs fit: the room has no network, so a hosted model cannot be tested in it.

## Money (`payouts.py`)
Bounties need escrow. `payout_state`: `none`, `deal` (an agreement exists on the escrow page; that page says what was
paid) or `not_arranged` (owed, no agreement yet; the owner can arrange it later).

## Routes (`/v1/outsidetesters`)
`GET /options`, `/mine`, `/arbiter-candidates`; `GET|POST /programmes`; under `/programmes/{id}`: `GET`, `POST close`,
`arbiter`, `arbiter/respond`, `arbiter/resign`, `PUT target`, `POST enroll`, `leave`, `GET enrollments`,
`POST enrollments/{eid}/vet`, `sessions`, `sessions/{sid}/ask`, `sessions/{sid}/close`, `GET|POST findings`,
`POST findings/{fid}/triage|dispute|arbitrate|withdraw|disclose|payout`, `GET badge`, `GET disclosures`.

## api.py
`badge(db, programme_id)` (counts only; says it is not a certificate), `hazard_reasons(text)`, `advance_due(db, now=None)`
(job, every 15 minutes: reminders, expired sessions, unanswered requests), `export_user_data`, `delete_user_data`.

## Events
Publishes `outsidetesters.programme_created|programme_opened|programme_closed|finding_submitted|finding_accepted`.
Consumes `user.deleted`: accepted findings keep their text with the tester anonymised, others are erased.
