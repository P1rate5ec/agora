# Stage: 01_discover

## Objective
Establish what is true in the repository and the outside world before anyone plans.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| repository root files, git state | 0-4 | source | yes | per brief |
| inherited claims listed by the orchestrator | 4 | claims | if any | each claim |

## Process
1. Scout traces the named behaviour end to end with `path:line` citations and runs the smoke check.
2. Scout re-derives each inherited claim with a command.
3. Researcher (if needed) answers one version- or vendor-dependent question from primary sources.
4. Up to 5 read-only agents in parallel, one question and a budget each.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `.agent_team/handoffs/<UNIT>-scout.md` | handoff format | architect, orchestrator |
| `.agent_team/handoffs/<UNIT>-researcher.md` | handoff format with sources and dates | architect |

## Verify
Every fact has a `path:line` or a source; every inherited claim has a re-derivation command and result; unknowns are listed.

## Approval
None; findings feed the spec.

## Failure Behavior
Cannot run the project: BLOCKED with the failing command. A contradiction goes to the founder as a question, not a guess.

## Loop
Single pass: discovery has no executable oracle.
