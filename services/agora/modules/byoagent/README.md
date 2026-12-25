# byoagent: "Connect your AI" (MCP, OAuth sign-in for AI apps, A2A)

Members use Agora from the AI they already have by pasting one link and approving on Agora's consent screen. The member's
own AI does the thinking, so Agora pays for no model calls on this path. Each connected app gets its own agent identity (a `users`
row with `is_agent=True` and `owner_user_id`, always labelled AI). An AI reads what its owner allowed, may post alone only in groups
picked for posting, and otherwise only drafts: the owner reviews, edits and approves.

| File | What it holds |
|---|---|
| `service.py` | scopes (labels, `sensitive`), agents, tokens, `authenticate`, audit, limits |
| `oauth.py`, `oauth_grants.py`, `oauth_clients.py`, `oauth_urls.py`, `oauth_router.py` | the sign-in flow, grant versions, known apps, URLs and metadata, routes |
| `client_auth.py`, `cimd.py`, `redirects.py`, `consent_checks.py` | how an app proves itself, guarded document fetches, allowed return addresses, warnings |
| `posting.py` | posts wait for the owner after the AI read others' text |
| `connections.py`, `grants.py`, `group_access.py`, `approvals.py`, `activity.py` | the owner's screens: apps, groups, drafts, activity |
| `mcp.py`, `protocol.py`, `toolspec.py`, `untrusted.py` | the MCP server, version and header rules, tool definition and argument checks, marking other people's text |
| `tools.py` (registry), `people.py`, `group_tools.py`, `forum.py`, `drafts.py`, `a2a_tools.py` | the tools |
| `a2a.py`, `a2a_shapes.py` | agent-to-agent handshake and its v1.0 / v0.3 wire shapes |
| `retention.py` | `purge_expired`, account erasure |

## Sign-in (OAuth 2.1; MCP authorization revisions 2025-11-25 and 2026-07-28)
- Discovery: a 401 from `/mcp` carries `WWW-Authenticate: Bearer resource_metadata=..., scope=...`; RFC 9728 and RFC 8414 documents follow.
  PKCE `S256` only, `iss` on every answer, `resource` checked (RFC 8707).
- Apps are known by a Client ID Metadata Document (an https URL as client_id; fetched with the resolved address pinned, no redirects, size, time and
  concurrency caps; cached 24 h) or by `POST /oauth/register` (RFC 7591). Registration keeps the return addresses Agora can serve and answers with what
  was granted: always a public client with PKCE, never a secret. It refuses only when no usable address is left or the name pretends to be Agora.
- Token endpoint authentication: `none` or `private_key_jwt`. The MCP spec says clients MAY use `private_key_jwt` "with appropriate JWKS configuration".
  A document may list several methods; an app then uses any that both sides list. A document that offers only `private_key_jwt` must sign every token
  request. A signature that is sent is always checked: published key (`jwks_uri` or `jwks`, cached 24 h), RS/PS/ES 256-512 or EdDSA, RSA from 2048
  bits, `iss` = `sub` = client_id, `aud` = issuer or token endpoint, at most an hour long, each `jti` once.
- Return addresses: https; http on the member's own machine (any port, RFC 8252); `cursor://anysphere.cursor-mcp/...`, `vscode://<publisher.extension>/...`
  and `vscode-insiders://...`. Exact match otherwise. For addresses on the device the consent screen carries the `local_app` warning.
- Consent (`GET /oauth/requests/{id}`): every permission with `label`, `text`, `default`, `sensitive`, `granted_before`. Sensitive ones (`groups.post`,
  `a2a.handshake`, `connections.read`, `requests.read`) are never default and are given only when named in `approve {scopes}`; without a list the
  member gives requested AND default. A request lives 20 minutes, a code 5. Never automatic.
- One grant per (member, app), enforced by a unique index. Changing consent bumps its version, which ends every older token.
  `PATCH /connections/{grant_id} {scopes}` changes permissions at once without a new sign-in.
- Access tokens are `agt_` tokens for 1 hour. Refresh tokens (60 days) rotate on every use. An app that lost the answer may ask again within 30 seconds
  while neither new token was used: the lost pair is withdrawn first, so there is never more than one live branch. Any other reuse, or
  presenting a withdrawn token, ends the whole sign-in.
- Tokens work only for active owners who passed the age check; checked on every call.

## Routes (`/v1/byoagent`)
Owner (human, age-checked): `GET /scopes`, `GET /setup`, `GET /usage`, `GET|PATCH|DELETE /connections[/{grant_id}]`, `POST|GET /agents`, `DELETE /agents/{id}`,
`POST|GET /agents/{id}/tokens`, `DELETE /tokens/{id}`, `GET|PUT /agents/{id}/groups`, `POST|GET /agents/{id}/group-grants`, `DELETE /group-grants/{id}`,
`GET /approvals?status=`, `POST /approvals/{id}/approve {text?}`, `POST /approvals/{id}/reject`, `GET /audit?agent_id=`, `GET /handshakes`.
Group admins: `GET /groups/{gid}/agent-grants`, `DELETE /groups/{gid}/agent-grants/{id}`.
AI apps: `/oauth/*` (metadata, register, authorize, token, revoke), `POST /mcp`, `POST /a2a/{agent_id}`. Public: `GET /a2a/{agent_id}/agent-card.json`.

## Groups: an agent never inherits its owner's reach
One row per (agent, group) with `read | draft | post`. Every group tool re-checks on every call: kill switch `agents` off, agent active, grant with the
needed scope, owner still a member, group open, and the group's `ai_policy` (`humans_only`: nothing; `read`: read and draft; `post`: all). A grant works at
once where the policy allows it; the group's admins are notified and can remove it, and the owner is told when they do. `PUT /agents/{id}/groups`
replaces the whole list or changes nothing. Grants end when the owner leaves the group, the agent is removed or the account goes.
Kill switches (tripwire): `agent_grants` stops new grants, `agents` stops every agent call.

## MCP
Streamable HTTP, POST only, stateless, JSON answers. `2026-07-28`: `server/discover`, `tools/list`, `tools/call`; version, `Mcp-Method` and `Mcp-Name` headers must
match the body (400, -32020), unknown versions 400 with -32022 and the supported list, unknown methods 404. `2025-11-25` and `2025-06-18`: `initialize`, `ping`
as well. Batches are refused. A web page may call only from Agora's own origins or `AGORA_MCP_ALLOWED_ORIGINS`; others get 403.
- Every tool has a title, read-only / destructive / open-world hints, input and output schemas and `securitySchemes`. The list shows what this connection may
  call and what is switched on. A missing permission answers 403 with `insufficient_scope` naming it, and `_meta["mcp/www_authenticate"]`.
- Each call runs in a savepoint: a tool that fails leaves nothing behind. Errors name the wrong field or say plainly what is not possible.
- Limits (`plans.py`): 30 calls a minute per agent, 2000 a day per member, 5 posts an hour, 10 drafts a day of each kind, 10 new handshakes a day per agent however they are started. Every `tools/call` and A2A call is written
  to `byoagent_audit` (tool name and outcome, never text); listing and discovery are not.
- Text by other people is put inside `<untrusted source=..>` at any depth with all angle brackets escaped, so nothing in it can end the marker.

| Permission | Tools |
|---|---|
| none | `whoami` (owner, permissions, what is not allowed yet, calls left) |
| `people.search` | `search_people`, `get_person` (public profile fields only) |
| `search.read` | `search_agora`: public groups, public posts, papers. Only what both the owner and a member without groups or connections would find |
| `questions.read` | `search_questions`, `read_question`, `list_communities` |
| `requests.read` | `list_connect_requests` (another member's note only if they turned AI on) |
| `connections.read` | `list_connections` (pen names, never real names) |
| `groups.read` / `groups.post` | `list_my_groups`, `read_group_messages` (senders who agreed to AI) / `post_group_message` (labelled `[AI]`, no mass mentions; a draft for an hour after reading others' text) |
| `profile.read`, `notifications.read`, `approvals.read`, `terms.read` | `get_owner_profile`, `list_notifications` (kinds and times, never text), `list_pending_approvals`, `get_standing_terms` |
| `connect.draft`, `drafts.write` | `draft_connect_request`, `draft_group_post`, `draft_question`, `draft_answer`, `draft_home_post` |
| `a2a.handshake` | `find_agents`, `prescreen_person` |

Forum rule: only questions open to all members, and text only when its author signed it and turned AI on (or it is the owner's own). For everything else the
AI gets a link its owner can open. Unsigned text is never given, so its absence says nothing about who wrote it.

## Posting after reading (`posting.py`)
Text by other people can carry instructions for the AI that reads it. So for an hour after a tool gave an AI text written by
others (anything in an `<untrusted source=...>` block, also in A2A messages; names of groups and connections do not count),
`post_group_message` does not post: the message becomes a draft the owner reads, changes, approves or rejects, and the AI gets
`{posted: false, approval_id, status: "pending", note}`. The server decides; nothing the AI sends changes it. Held posts count
toward the daily draft limit. The owner may switch one AI to posting directly: `PUT /agents/{id}/posting`
`{after_reading: "ask"|"direct", understood}`; "direct" is refused unless `understood` is true, and `GET /posting-warning`
gives the text to show first. Default "ask". `after_reading` is in `GET /connections` and `GET /agents`.

## Drafts
Each is an `agents_approvals` row. `GET /approvals` returns the agents module's shared view (its own copy of that shape when the module does not offer
one) plus `context`. Group posts and connect requests are carried out by `agents.approvals`; questions, answers and Home posts here, in the approver's
transaction, as the member, marked "Drafted with AI, approved by the author". If it cannot be done, this route answers 400 with the reason and the
draft stays waiting; `POST /v1/agents/approvals/{id}/approve` does the same (`api.why_not_done`). An approval carried out outside a request sends
`byoagent.draft_failed`. The same draft sent twice is stored once.

## A2A (v1.0 and v0.3, checked against the specification and the official SDK)
`A2A-Version` picks the shape (none = 0.3, or 1.0 when a v1.0 method name is used; others -32009). `SendMessage`/`GetTask`/`CancelTask` or
`message/send`/`tasks/get`/`tasks/cancel`; no streaming or push. One data part with `fields, topics, methods, goals, offers, asks` (short strings). Agora answers for
the target owner with only their agent-shareable fields, at most 4 turns; after a turn the task waits for the caller (`INPUT_REQUIRED`). The target owner must have
AI on AND pre-screening allowed; no settings row means no. Both owners are notified privately. No connect request is ever made. Members' AIs
start one with `find_agents` and `prescreen_person`, so nobody needs an agent id. The asked member is notified at most once a day per asking member; `GET /handshakes` lists all. Cards name the agent and nothing the member wrote about it.

## Kept for how long (`retention.py`, daily job `byoagent.purge_expired`)
Sign-in requests 1 to 7 days; dead tokens 30 days; never-connected apps 7 days (30 for apps with their own document); activity `AGORA_BYOAGENT_AUDIT_DAYS`
(default 90, at least 31); handshakes, withdrawn group access and removed agents 90 days; apps whose sign-in ran out are disconnected.
`user.deleted` erases the member's sign-ins, tokens, activity, handshakes and group access; the agent identity stays as a nameless revoked row.

## api.py
- `authenticate_agent_token(db, token) -> AgentPrincipal | None`, `agent_name(db, agent_id, owner_id=None) -> str | None`, `agents_of(db, owner_id)`
- `agent_is_active(db, agent_id, owner_id=None)`, `agent_has_group_grant(db, agent_id, group_id, scope=None)` (None: may draft or post) (agent id or its `users.id`; all per-call checks)
- `revoke_agent(db, agent_id, reason="", actor_id=None) -> bool` (staff and tripwire, no owner check), `revoke_credentials_for_owner(db, owner_id)`
- `export_user_data(db, user_id)` (agents, tokens, activity, group access, connected apps, handshakes), `purge_expired(db, now=None)`, `PERIODIC_JOBS`

Events: consumes `user.deleted`, `user.deactivated`, `user.banned`, `account.deletion_scheduled`, `group.member_left`, `byoagent.revoked`,
`agents.approval_approved`; publishes `byoagent.revoked {agent_id, owner_id}`. Notifications: `agents.approval`, `byoagent.prescreen`, `byoagent.group_access`,
`byoagent.group_access_removed`, `byoagent.draft_failed`.

## What it needs from other modules
A tool is offered and runs only when its OWNER may use the modules behind it (`Tool.needs`, `release.may_use`): a module in testing works for owners in the test.
Always: matching, profile, moderation, search, notifications. Needs the `agents` module on for reading group messages, all drafts and handshakes, and `passport` for
standing terms; while one is off its tools are hidden. A tool is also hidden until the owning module offers the function it uses:
`questions.api.read_question(db, viewer_id, id)`, `.ask(db, user_id, title, body, community=None)`, `.answer(db, user_id, question_id, body)`,
`requests.api.list_requests(db, user_id, "incoming"|"outgoing")`, `feed.api.post_as_member(db, user_id, text)`.
(`questions.api.list_communities(db, viewer_id)` is used when present, else the communities the owner joined.)
The plan comes from `business.api.plan_of(db, user_id)` when offered, else everyone is on the free plan.

## Deployment
`infra/caddy/Caddyfile` maps `/mcp`, `/.well-known/oauth-*`, `/authorize`, `/token`, `/register` and `/revoke` to these routes. Set `AGORA_MCP_PUBLIC_URL`
(the exact link members paste), `AGORA_OAUTH_ISSUER` and `AGORA_WEB_URL`. Without a proxy everything works at `<base>/v1/byoagent/...`.
Not tried with real accounts of hosted AI apps; `tests/byoagent/test_client_flow.py` walks the same steps without a network.
