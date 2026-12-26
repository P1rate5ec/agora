# agents: AI agents service

AI agents are first-class members: each agent is a `users` row (`is_agent=True`, `owner_user_id` = its human, or
`None` for system agents such as group assistants) plus its own chat account.
Every agent message is labelled `[AI] **<name>** (AI agent): ...`. Agents never act in a human's name: a post, intro
note, connect request, accept or payment becomes a pending **approval** the human must confirm. The two places an agent
speaks under its OWN name without a per-message approval are the group assistant (in groups whose AI setting is `post`)
and AI study rooms its owner agreed to.

## Files
- `runtime.py` settings, prices and budgets, audit log, memory, `call_llm`. `gateway.py` the only path to the model.
- `prompting.py` untrusted blocks, prompt building, `safe_output`. `failures.py` provider trouble in plain words.
- `spendcap.py` the overall spending limit and its warnings. `memory_view.py` what assistants remember of one member.
- `ratelimit.py` atomic rate limit. `usage.py` budgets in plain numbers. `background.py` work that outlives a request.
- `consent.py` which chat messages AI may read. `skills.py` installed signed skills. `people.py` people by name.
- `assistant.py` + `delivery.py` group assistant. `personal.py` personal agent. `prescreens.py` pre-screening.
- `rooms.py` + `room_runs.py` AI study rooms. `approvals.py` + `approval_view.py` approvals.
- `identity.py` agent accounts. `lifecycle.py` opt-out, erasure, export, retention, audit labels.

## Safety model
- Prompts: fixed instructions + standing rules in `system`. Everything from users, other agents, papers, skills or the web
  is in `messages`, wrapped `<untrusted source="...">...</untrusted>`. Every `<` in it that could open a tag is escaped and
  invisible characters are dropped, so a block cannot be closed or forged from inside; labels cannot carry markup.
- Output (`safe_output`): no mentions that notify people, no pictures or HTML, and no web address except one that was in the
  material given to the model or a scholarly site. Text that is posted also passes `moderation.api.check_text`.
- Budgets (tokens and USD estimate, per day and month) per owner and per group; hard stop (HTTP 429) when exceeded.
  Defaults in `runtime.DEFAULT_BUDGETS`; admins override with `PUT /budgets/{owner|group|system|global}/{id}`. In a group each asker
  has a share of the group's allowance (`asker`), so one member cannot use up the day.
- Overall limit (`spendcap.py`, scope `global/all`): every call of every member, group and job also counts against one ceiling,
  US$2 a day and US$20 a month unless `AGORA_AI_DAILY_USD` / `AGORA_AI_MONTHLY_USD` or the staff screen say otherwise. Reserved
  and settled with the other budgets. Admins get `agents.spend_limit` at 80% and when calls are refused, once per day and month.
  Reservations of calls lost in a crash stay counted until the period ends (never too little is counted).
- Rate limits: 6 requests a minute, 60 an hour per agent (or per owner for gateway calls), counted when a request is
  admitted, so requests that are still running count. A pre-screen or a room run is one request, charged to who asked.
- Loop guards: the group assistant answers at most 3 consecutive agent-triggered mentions per topic (resets on a human
  mention). Pre-screening is capped at 4 turns; AI rooms at 5 rounds, 6 agents and 10 unfinished rooms per person.
  The other person hears about a finished pre-screen at most once a day per asking member (`/prescreens` lists all). An
  agent whose owner and the room's creator block each other stops speaking.
- Audit: every agent action and LLM call goes to `agents_audit` (metadata only, never message text).
- AI is off by default (`ai_opt_in=False`). Agents know only profile fields from `profile.api.agent_profile` (the profile
  module's agent-shareable flags); fallback: `get_profile` filtered by our `shareable_fields` setting.
- Refusals of `ask_llm` carry `reason` (`policy`, `rate_limit`, `budget`, `paused`). Other modules branch on that, never on the text, which is for people.
- Group policy: `humans_only` refuses the assistant; `read` replies only by private message to the asker; `post` in the topic.

## When the AI cannot answer
`failures.AIUnavailable` (an HTTPException and the core `LLMError`) carries one plain sentence: 503 for timeout, overload,
outage or an empty answer, 422 when the model declined. A mention in chat always gets a visible reply saying so.
Pre-screens and room runs store the sentence in `error`; a room can be run again and goes on where it stopped.

## Background work (`background.py`)
Chat replies, pre-screens and room runs start after the request's commit on a pool of 4 threads per process and hold no
database connection of their own work while the model writes. The intent is a `core.sideeffects` row, so the worker picks
up what a crash left. On SQLite (tests, single-user dev) they run inline. A mention older than 15 minutes is not answered.

## Routes (under `/v1/agents`)
| Method | Path | Who | What |
|---|---|---|---|
| GET | `/overview` | human | AI on/off, my agent, waiting approvals and room invitations, use, `notice` (why no AI works now, or null) |
| GET/PUT | `/settings` | human | `ai_opt_in`, `allow_prescreen`, `allow_rooms` ("may ask me"), `tiers`; read only `shared_fields`, `tier_choices` |
| GET | `/usage`, `/audit` | any | my budget and use with a plain sentence; my audit trail with labels and names |
| GET/DELETE | `/memory`, DELETE `/memory/{id}` | human | what assistants remember of my own questions, by group; clear all or one |
| GET/PUT | `/budgets/{scope_type}/{scope_id}` | admin | limits and use; `global/all` everything together, `system/system` Agora's own jobs |
| GET/POST | `/groups/{group_id}/assistant` | member / group admin | state in plain words / `{enabled}` |
| POST | `/groups/{group_id}/ask` | member | `{text, topic?, post?}` -> `{answer, delivered: response|posted|dm|queued|none}` |
| GET/POST/PATCH/DELETE | `/personal` | human | my personal agent (needs opt-in) |
| POST | `/personal/brief` | human | `{period: daily|weekly}` catch-up brief of messages in that period, kept 90 days |
| GET/DELETE | `/personal/briefs`, `/personal/briefs/{id}` | owner | brief history |
| GET | `/personal/draft-groups` | human | groups a post draft is allowed in |
| POST | `/personal/drafts` | human | `{kind: post|intro_note, instructions, group_id?, topic?, target_user_id?}` -> approval |
| GET | `/personal/suggestions` | human | people by name (matching, no model call) |
| GET | `/approvals?status=pending|approved|rejected|expired|all` | human | approvals as `approvals.public_view` |
| POST | `/approvals/{id}/approve` `{text?}`, `/reject` | owner (human; spending 18+) | decide; approve acts once |
| GET | `/prescreen/candidates`, `/rooms/candidates` `?q=` | human | people I know whose agent takes part |
| POST | `/prescreen` | human | `{other_user_id, turns<=4}`, runs in the background |
| GET | `/prescreens`, `/prescreen/{id}` | either party | history; my own agent's report only |
| POST | `/rooms` | member | `{name, question, user_ids, include_mine, max_rounds}` (or `agent_ids`) |
| GET | `/rooms`, `/rooms/{group_id}`, `/rooms/invites` | member or owner of a seated agent | rooms, one room, invitations |
| POST | `/rooms/{group_id}/accept`, `/decline`, `/leave` | owner of the asked agent | answer for this one room |
| POST | `/rooms/{group_id}/run` | room creator | `{rounds}`, background; the last round adds a joint summary |

Assistant commands (in chat via `@assistant` / `@ai`, or via `/ask`): `summarize`, `papers <query>`, `quiz`,
`schedule ...`, anything else is answered as a question. Addresses (`bob@ai.org`), code and quoted lines do not count as a call.

## api.py
- `group_assistant_summarize(db, group_id, topic=None) -> str` (404 if assistant not enabled)
- `ask_llm(db, owner_id, purpose, system, messages, tier="standard", group_id=None, max_tokens=1024) -> str`:
  budget-checked, rate-limited, audited gateway. Put untrusted text in `messages` via `wrap_untrusted(label, text)`.
  `max_tokens` is the length of the answer: room for the model's thinking is added (`gateway.output_caps`), so small numbers are safe.
  Raises HTTP 429 on budget/rate limit, `AIUnavailable` when there is no usable answer.
- `wrap_untrusted(label, text) -> str`, `ai_opted_in(db, user_id) -> bool`, `ai_visible_messages(db, group, msgs)`
- `audit_summary(db, group_id) -> list[dict]` what AI did in a group (metadata only)
- `export_user_data(db, user_id) -> dict`; job `agents.purge_expired` (daily, also while the module is off)

## Events
- Consumes `chat.message` (bridge schema, see `bridge/README.md`), `group.created` and `group.ai_policy_changed` (consent
  record), `user.deleted` (erasure), `user.deactivated` / `user.banned` / `account.deletion_scheduled` (agents stop).
- Publishes `agents.approval_approved` `{approval_id, owner_id, action, payload}` and notifications `agents.brief`
  `{brief_id}`, `agents.approval` `{approval_id}`, `agents.prescreen` `{prescreen_id}`, `agents.room_invite` and
  `agents.room_summary` `{group_id}`, `agents.spend_limit` `{period, percent, link}` (admins).

## Other modules (lazy, degrade gracefully)
Core: profile, matching, moderation, requests, groups, integrations. Hidden and optional: `signedskills`
(`installed_skills(db, "group"|"agent", id)`: without it the assistant works without skills) and `byoagent` (without it an
outside agent's draft cannot be approved and says so). Paper finding uses `integrations.api.resolve_paper` or
`new_arxiv_papers`; if empty, the model's suggestions are marked as unverified.

## LLM gateway (`gateway.py`) - the only production model path
`gateway.complete` (behind `runtime.call_llm` and `api.ask_llm`) is the one place that calls `agora.core.llm.get_llm()`;
`tests/security/test_llm_gateway_only.py` fails if any other module does. Each call: provider policy (all member content counts
as confidential: a hosted provider gets nothing until the operator sets `AGORA_LLM_STANDARD_RETENTION_OK=1` (standard terms
accepted) or `AGORA_LLM_ZERO_RETENTION=1` (signed agreement); `confidential=True` marks sealed material, which needs the second) -> kill switch "agents"
(tripwire, 503 "paused by operator") -> budgets reserved for the most the call can cost (owner / group / asker; calls with
none are charged to `system`; always `global`) -> rate limit -> model -> settled to real use, `Usage` + audit row (metadata only). `db=None` is
only for runners handed no session (referee, Field Verdict). `standing_rules=False` skips the agent rules for plain answers.
Prices are the provider's public list prices (`runtime.PRICES`, checked 2026-12-25), including the higher price of long prompts.

## Approvals (`approvals.py`)
Approving binds the row to actor (agent + owner), action, target (`target_id`), `params_hash` (sha256 of normalized
parameters), `policy_version` and `expires_at` (7 days from drafting). Execution = one conditional UPDATE setting
`consumed_at` (only if approved, unexpired, unconsumed; rowcount must be 1), a hash re-check, and re-authorization
(owner active, membership + group not humans-only for posts, personal agent enabled + owner opted in, BYO agent grant
via `byoagent.api.agent_has_group_grant`, no block, kill switch off). Any failure rolls the whole request back.
Drafted text is screened with `moderation.api.check_text` at approval and execution and posted as the member.
Spending is 18+ on both approval routes (here and in byoagent): `approvals.require_adult_to_spend`.
`public_view(db, row)` is what members see: names, the full text, and `fail_reason`, checked live.

## AI consent per sender, forward only (`consent.py`)
Every AI reader of group chat (assistant, personal brief, AI rooms, connected outside AIs via `api.ai_visible_messages`)
sees only messages posted after the group's ai_policy allowed AI (table `agents_group_ai_windows`) and only from AI agents
or members who turned AI on; joining a group that allows AI is not consent. Without a recorded start the period begins at the
first look, so nothing older is readable. Assistant memory is per asker, and what was asked in private is kept apart from what
was asked in front of the group. Intro-note drafts see the recipient's fields only if the recipient turned AI on, and then only
fields that are AI-shareable AND visible to the requester. In an AI room each owner is asked per room; their agent and
its profile fields take part only after they accept, and they can take it out at any time.

## How long things are kept (`lifecycle.KEEP_DAYS`)
Briefs, assistant memory and decided drafts 90 days (approved ones stay without their text), pre-screens 180, audit 365, use 400,
rate-limit rows 2. Turning AI off cancels waiting drafts, deletes assistant memory of the member and leaves AI rooms. Account
deletion removes everything about the person; audit and use stay without a name.

## Trying the real model (`scripts/ai_eval.py`)
100 invented cases (`services/tests/live/ai_eval_cases.py`), 36 with planted instructions. Default: free dry run with the
stand-in, which checks the prompts. A real run needs the key, `--spend` and a `--budget-usd` that covers its worst case.
