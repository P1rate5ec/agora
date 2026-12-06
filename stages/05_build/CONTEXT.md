# Stage: 05_build

## Objective
Make one feature's frozen tests pass per implementer dispatch, inside a worktree.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| feature entry and criteria | 4 | runner | yes | this feature |
| plan section | 4 | architect | yes | this feature |
| frozen test names | 4 | protected.json | yes | this feature |
| last failure evidence | 4 | runner/verifier | after a failed try | first error |

## Process
1. Orchestrator dispatches the implementer with the brief (eight parts).
2. Implementer runs tests first, implements narrowly, commits with explicit paths.
3. Orchestrator records the result with `team_state.py iter` and obeys its exit code.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| commits on the worktree branch | git | verifier |
| `.agent_team/handoffs/<UNIT>-implementer.md` | handoff format | orchestrator only (never the verifier) |

## Verify
Aggregate check green in the worktree; `check-oracle --tree <worktree>` exits 0.

## Approval
None inside the loop. Nothing is pushed, merged remotely or deployed.

## Failure Behavior
`iter` exit 3: the feature is blocked; note it, continue with independent features, tell the founder.

## Loop
Kind: build-down
Oracle: the project's aggregate check (lint, types, unit, integration) plus the feature's frozen tests; green means all exit 0. Green is not acceptance.
Oracle protection: sha256 freeze in `.agent_team/protected.json`; `guard_paths.py` denies edits; `check-oracle --tree` before every accept.
Held-out check: the specs in the uncommitted `.agent_team/heldout/` from stage 04, run only by the verifier from the main checkout.
Unit per iteration: one feature from `features.json`.
Revises against: the first failing line recorded by `iter`, or the verifier's findings.
Mutable / protected: product code and new tests / frozen files and all of `.agent_team/` runner files.
Isolation: `isolation: worktree` per implementer dispatch; baseline commit in `state.json`.
Worker / judge: implementer (standard tier) / verifier (deep tier) plus the executable oracle.
Runner: `team_state.py iter` (exit 3 stops) and `accept` (resets the no-progress count), obeyed by the orchestrator.
State: `features.json`, `state.json`, `progress.md`, git commits; read first, updated last.
Context: fresh per dispatch with the brief and handoff files (subagents start fresh).
Stop: all features pass; 5 tries on one feature (passing or failing); same first error 3 times in a row; no progress: 10 tries in a row with no feature accepted; 60 tries per run; wall time and cost: the founder to set (open decision 2), and every headless run sets `--max-budget-usd`; BLOCKED from the implementer.
On stop: accepted features stay merged locally; blocked ones are listed with evidence in the report to the founder.
Single-pass baseline: not yet measured (candidate AGT-C13).
