# Stage: 09_record

## Objective
Record what happened and what was learned, for the next session and the weekly review.

## Inputs
| Path or source | Layer | Authority | Required | Relevant section |
|---|---:|---|---:|---|
| `.agent_team/progress.md`, verdicts, release record | 4 | team | yes | this session |

## Process
1. Scribe writes `docs/sessions/<date>-<topic>.md`.
2. Scribe follows the wiki's AGENTS.md, appends the log entry, and updates the project page's `## Lessons learned`, citing which method candidate each lesson confirms or challenges.
3. Orchestrator reports to the founder.

## Outputs
| Path | Schema or format | Consumer |
|---|---|---|
| session log, wiki log entry, project page lessons, agent log | Markdown | next session, weekly review |

## Verify
Log entry exists for the date; lessons name a candidate id or a rulebook principle; no secrets or personal data.

## Approval
None.

## Failure Behavior
Wiki unreachable: write the lessons to the session log and tell the founder.

## Loop
Single pass.
