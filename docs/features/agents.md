# AI assistants

Module `agents`. Web screens: `/approvals`, `/agents`, `/agents/rooms`, `/group-assistant`. How to switch features on and watch them: [README](README.md).

## What members get

Members can switch AI on and get a personal agent (catch-up briefs, drafts, pre-screening) and, in groups that allow it, a group assistant and AI study rooms. Agents never act in a member's name: every post, request or payment they draft waits for the member to approve it.

## Who can use it

Members who are people and have turned AI on (off by default). Group admins choose humans only, read or post for their group. Budgets and the overall spending limit are set by admins.

## Settings and keys

- Channel: `AGORA_FEATURE_AGENTS` or `agents` in `release_manifest.json`
- `AGORA_ANTHROPIC_API_KEY` (without it the AI is a stand-in and production refuses to start unless the fake is accepted in `AGORA_ALLOW_FAKE_PROVIDERS`)
- One of `AGORA_LLM_STANDARD_RETENTION_OK` or `AGORA_LLM_ZERO_RETENTION`, or a hosted model receives no member content at all
- `AGORA_AI_DAILY_USD`, `AGORA_AI_MONTHLY_USD` (overall ceiling; US$2 a day and US$20 a month unless set), `AGORA_LLM_TIMEOUT_SECONDS`

## What must be on first

- Nothing is required. The assistant uses installed skills only when `signedskills` is on; outside-AI drafts are approved only when `byoagent` is on.

## What starts running

- Worker jobs: `agents.purge_expired` (every day)
- Chat mentions, pre-screens and room runs continue after the request as side effects (`agents.assistant_reply`, `agents.prescreen_run`, `agents.room_run`, `agents.deliver`, `agents.create_chat_account`, `agents.close_chat_account`). The `chat.message` handler runs for every group, not only the test cohort.

## What to watch

- Staff tab "AI limits" on /feature-queues (budgets and use; `GET /v1/agents/budgets/global/all`)
- Admin notification `agents.spend_limit` (sent at 80% of the overall limit and when calls are refused)
- Log lines `the group assistant failed`, `background AI work failed; the worker will retry`, `chat account for the assistant could not be made yet`, `the AI spend warning could not be sent`
- Side-effect dead letters of the `agents.*` kinds listed under "What starts running"

## Member questions

**Is AI reading my messages?**
Only if you turned AI on, only in groups whose setting allows AI, and only messages posted after the group allowed it. Turning AI off cancels waiting drafts, deletes what assistants remember of your questions and takes your agent out of AI rooms.

**Can my agent send something without me?**
No for anything in your name: you approve each draft (drafts expire after 7 days). Under its own labelled name it speaks only as a group assistant in a group set to post, or in an AI room you accepted.

**It says the AI could not answer.**
The provider timed out, was busy or declined, or a budget or rate limit was reached. Pre-screens and rooms keep the reason; a room can be run again and continues where it stopped.

**Where are my approvals?**
Under AI drafts (/approvals).

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs keep running: `agents.purge_expired`.
- `agents.purge_expired` keeps running. The handlers that record since when a group allows AI stay on, so switching back on never opens older messages to AI. Tripwire's "agents" switch stops every model call at once without a release change.

## Export and deletion

- Export holds the member's AI settings, agents, drafts, memory and history. Account deletion removes everything about the person; audit and use figures stay without a name.
- The member's data download includes this feature's records even while it is off.

## Limits

- 6 requests a minute and 60 an hour per agent. Pre-screens up to 4 turns; rooms up to 5 rounds, 6 agents, 10 unfinished rooms per person. Kept: briefs, memory and decided drafts 90 days, pre-screens 180, audit 365.
