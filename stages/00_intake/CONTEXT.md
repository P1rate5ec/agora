# Stage: 00_intake

## Objective
Turn the founder's request into an outcome, a done signal and an effort level the team can act on.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| the founder's message | 4 | the founder | yes | all |
| project `CLAUDE.md` / `AGENTS.md` | 0 | project | yes | invariants |
| `.agent_team/decisions.md`, `progress.md` | 4 | prior runs (claims) | if present | last 40 lines |

## Process
1. Run `team_state.py status` and `check-oracle` (deterministic).
2. State the outcome without naming agents or AI, the actor, the done signal, the risks and what stays human-only (judgment).
3. Pick the effort level from the method's effort table; note the stages skipped.
4. Ask the founder only questions that change the goal, each with a recommendation; record answers with `team_state.py note --decision`.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| `.agent_team/decisions.md` entry | Markdown line | every later stage |

## Verify
The intake note names outcome, done signal, effort level and human-only actions; no stage starts before the founder confirms the goal.

## Approval
The founder confirms the goal and done signal in words; the orchestrator records his quote.

## Failure Behavior
The founder unreachable: stop after intake and say what is waiting on him. No guessing of goals.

## Loop
Single pass: no oracle; the judge is the founder.
