# Stage: 07_review

## Objective
Find correctness, security and scope defects in the accumulated diff before release.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| diff since baseline | 4 | git | yes | all |
| REQ list | 4 | spec | yes | ids |
| security checklist in the reviewer file | 3 | method | yes | all |

## Process
1. Reviewer (one lens, or two in parallel for risky features) reviews in a fresh context and runs a secret scan over the diff.
2. Orchestrator counts the round with `team_state.py review RELEASE` (or a feature id for a per-feature review) and triages each finding.
3. Fix-now findings on an accepted feature: `team_state.py reopen <id> --reason "<finding>"`, then back through 05 and 06.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `.agent_team/handoffs/<UNIT>-reviewer.md` | findings by severity with path:line | orchestrator, the founder |

## Verify
No open BLOCKER; secret scan command and result recorded.

## Approval
The founder sees open MAJOR findings before any release.

## Failure Behavior
Round cap reached (exit 3): open findings go to the founder.

## Loop
Kind: review
Oracle: the verifier's executable checks on each fix; the reviewer is a gate, not the oracle.
Oracle protection: as stage 05.
Held-out check: as stage 05.
Unit per iteration: one review round.
Revises against: the reviewer's findings.
Mutable / protected: as stage 05.
Isolation: as stage 05.
Worker / judge: implementer / reviewer, then verifier.
Runner: `team_state.py review` (cap 3); fixes go through stage 05's `iter`, so its no-progress and budget stops apply.
State: reviewer handoffs, progress.md.
Context: fresh reviewer each round.
Stop: no open blocker; 3 rounds; no progress: a round that closes no finding ends the loop; wall time and cost: the founder to set (open decision 2).
On stop: open findings listed for the founder.
Single-pass baseline: not yet measured.
