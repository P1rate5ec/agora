# Stage: 03_plan

## Objective
Turn the approved spec into a mechanical plan and a JSON feature checklist.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| approved spec | 4 | the founder-approved | yes | all |
| discover handoffs | 4 | facts | yes | file map |

## Process
1. Architect writes `docs/plan/<date>-<topic>.md`: files, interfaces, migrations, first test and expected failure, ordered steps, commands, rollback, non-goals.
2. Architect writes `.agent_team/handoffs/features-proposed.json`, one dispatch-sized feature each, with criteria and check commands and `passes: false`.
3. Orchestrator loads it: `team_state.py load-features .agent_team/handoffs/features-proposed.json` (deterministic validation).

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `docs/plan/<date>-<topic>.md` | Markdown | test-author, implementer |
| `.agent_team/features.json` | JSON, validated by team_state.py | runner, verifier |

## Verify
`load-features` exits 0; every REQ appears in some feature's `reqs`; features list disjoint files where possible.

## Approval
None beyond the spec gate, unless the plan changes scope (back to the founder).

## Failure Behavior
Source contradicts the spec: stop and return to 02 with the evidence. No silent redesign.

## Loop
Single pass.
