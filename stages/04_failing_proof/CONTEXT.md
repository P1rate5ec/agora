# Stage: 04_failing_proof

## Objective
Write the tests that define done for each feature and show them failing for the stated reason.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| `features.json` | 4 | runner | yes | criteria |
| plan | 4 | architect | yes | first-test lines |

## Process
1. Test author writes unit, integration and end-to-end tests per criterion, plus negative controls.
2. Runs them; records RED command, exit code and first failing line per test.
3. Writes the held-out check under `.agent_team/heldout/` (git-ignored, so it never reaches the implementer's worktree).
4. Test author commits the tests and fixtures with explicit paths; worktrees branch from this HEAD (`worktree.baseRef: head`).
5. Verifier confirms each criterion is checkable (sprint contract); the orchestrator records it with `team_state.py confirm <id>`.
6. Orchestrator freezes after the commit: `team_state.py freeze --glob <test and fixture globs>`.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| tests and fixtures | project's test framework | implementer, verifier |
| `.agent_team/protected.json` | sha256 per file | guards, accept |
| `.agent_team/heldout/` | held-out specs, uncommitted | verifier |

## Verify
Each new test failed for the stated reason (not import or harness errors); pre-existing failures are listed; `check-oracle` exits 0 after freeze.

## Approval
the founder approves only if a criterion had to change.

## Failure Behavior
Harness broken: repair it first (a broken environment is not a valid RED). A test that passes first time is explained or rewritten.

## Loop
Single pass.
