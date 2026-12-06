# Stage: 08_release

## Objective
Prepare a reversible release for the founder to run or approve; never run it.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| verdicts and review handoffs | 4 | team | yes | all |
| project deploy docs | 3 | project | yes | runbook |

## Process
1. Release steward writes `docs/release/<date>-<version>.md`: changes, backing verdicts, replaced version, migration order, flags, staged rollout, tested rollback, last restore date, alert thresholds.
2. Lists each external command in order with its check.
3. Orchestrator brings it to the founder; records each yes with `team_state.py gate <name> --quote`.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `docs/release/<date>-<version>.md` | Markdown | the founder |

## Verify
CI, rollback and backups exist before a first user-facing release; implemented, tested, deployed and verified-live are listed separately.

## Approval
Human-only: the founder runs or approves every push, merge, deploy, migration, store submission and secret change; the bash guard prompts him.

## Failure Behavior
Missing CI, rollback or restore-tested backup: BLOCKED. A failed live check triggers the written rollback, by the founder.

## Loop
Single pass.
