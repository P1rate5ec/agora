# Stage: 02_spec

## Objective
Write the change specification with numbered requirements and checkable acceptance criteria.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| discover handoffs | 4 | facts | yes | all |
| domain method `SKILL.md` and the rule ids the brief names | 3 | the founder's method | if one applies | named rules |
| decisions.md | 4 | the founder | yes | all |

## Process
1. Architect writes `docs/spec/<date>-<topic>.md`: outcome, actors, non-goals, REQ ids, acceptance criteria with check type, schemas, state transitions, errors, approvals, idempotency, rollback, loop check per stage.
2. Open decisions become `Q-<n>` with options and a recommendation.
3. Reviewer reviews the spec in a fresh context; findings by severity.
4. Orchestrator counts each round with `team_state.py review SPEC` (cap 3) and triages findings; architect revises once per round.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `docs/spec/<date>-<topic>.md` | Markdown with REQ ids | planner, verifier |
| `.agent_team/handoffs/<UNIT>-reviewer.md` | findings by severity | orchestrator |

## Verify
Every REQ maps to at least one check; every external side effect maps to an approval and idempotency rule; every looped stage names an oracle and budget.

## Approval
The founder approves scope and answers each `Q-<n>`; recorded with `team_state.py gate scope --quote`.

## Failure Behavior
Review cap reached with open blockers: take them to the founder.

## Loop
Kind: review
Oracle: none executable; the reviewer is a gate and the founder approves scope, so this is a bounded review, not a goal-seeking loop.
Oracle protection: not applicable.
Held-out check: the founder's scope approval.
Unit per iteration: one review round.
Revises against: the reviewer's findings.
Mutable / protected: `docs/spec/` / everything else.
Isolation: the feature branch; nothing runs.
Worker / judge: architect / reviewer, then the founder.
Runner: `team_state.py review SPEC` (cap 3).
State: reviewer handoffs, progress.md.
Context: fresh reviewer each round.
Stop: no open blocker; 3 rounds; a round that closes no finding.
On stop: open findings go to the founder with the spec.
Single-pass baseline: not yet measured.
