# Stage: 06_verify

## Objective
Judge one feature against its original criteria by executing them.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| REQ ids and criteria | 4 | spec, features.json | yes | this feature |
| diff or worktree and commit | 4 | git | yes | all |
| gate commands and held-out check | 3/4 | plan, stage 04 | yes | all |

## Process
1. Verifier records commit; returns BLOCKED if it wrote any code under test.
2. Runs `check-oracle --tree <worktree>`, the aggregate gates, one command per criterion, the end-to-end run as a user, and the held-out check from `.agent_team/heldout/`.
3. Inspects the diff for scope, secrets, weakened tests and special-casing.
4. Writes the verdict JSON and a handoff.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `.agent_team/verdicts/<UNIT>.json` | verdict format in briefs.md | `team_state.py accept` |

## Verify
`team_state.py accept <UNIT> --verdict ... --tree ...` exits 0 (deterministic: distinct identities, every check exit 0, held-out present, oracle intact).

## Approval
A PASS authorizes a local merge only, and only once the founder has answered open decision 3 or said yes for this run. Never a push, a merge to main or a deploy.

## Failure Behavior
FAIL returns to 05 with findings; a criterion changes only with the founder's recorded yes, before re-verification.

## Loop
Single pass per feature (it is the judge of the stage 05 loop).
