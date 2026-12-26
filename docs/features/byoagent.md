# Connect your AI

Module `byoagent`. Web screens: `/connect-ai`, `/own-agent`. How to switch features on and watch them: [README](README.md).

## What members get

Members connect the AI app they already use to Agora by pasting one link and approving on a consent screen. The AI reads only what was allowed, and drafts for the member to approve unless they allowed posting in a chosen group.

## Who can use it

Members who are people and passed the age check. While in labs, alpha or beta only cohort members can connect; put agent owners in a cohort by id because an agent token carries no sign-in roles.

## Settings and keys

- Channel: `AGORA_FEATURE_BYOAGENT` or `byoagent` in `release_manifest.json`
- `AGORA_MCP_PUBLIC_URL` (the link members paste), `AGORA_OAUTH_ISSUER`, `AGORA_WEB_URL`, `AGORA_PUBLIC_BASE_URL`
- `AGORA_MCP_ALLOWED_ORIGINS`, `AGORA_EGRESS_PROXY`, `AGORA_BYOAGENT_AUDIT_DAYS` (optional; activity kept 90 days by default)

## What must be on first

- The manifest keeps it off unless these are on: `agents`.
- `agents` (required by the manifest, on the same channel or wider). Standing terms need `passport`; other tools show only when their module is on for the owner.
- The reverse proxy routes in infra/caddy for `/mcp`, `/.well-known/oauth-*`, `/authorize`, `/token`, `/register`, `/revoke`

## What starts running

- Worker jobs: `byoagent.purge_expired` (every day)
- A daily purge; drafts approved by the owner are carried out on `agents.approval_approved`.

## What to watch

- Access log for `/v1/byoagent/mcp` and `/v1/byoagent/oauth/*` (401, 403, 429)
- Log lines `mcp tool %s failed`, `mcp internal error`, `a2a call failed`, `an approved draft could not be carried out`
- Notification `byoagent.draft_failed`

## Member questions

**Which link do I paste?**
The one shown on Connect your AI (/connect-ai).

**Why did my AI's post not appear?**
After an AI reads other people's text, its posts wait for your approval for an hour, unless you changed that for that AI.

**How do I disconnect it?**
Remove the connection on Connect your AI; its tokens stop working at once.

**What can it see?**
Only the permissions you ticked; sensitive ones are never on by default. It sees pen names of connections, not real names.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs keep running: `byoagent.purge_expired`.
- `byoagent.purge_expired` keeps running. Discovery, sign-in and MCP addresses answer 404. A group member leaving still removes their agents' grants. Tripwire "agents" stops all agent calls, "agent_grants" stops new grants.

## Export and deletion

- Export covers agents, tokens, activity, group access, connected apps and handshakes. Account deletion erases sign-ins and activity; the agent identity stays as a nameless revoked row.
- The member's data download includes this feature's records even while it is off.

## Limits

- 30 calls a minute per AI, 2000 a day per member, 5 posts an hour, 10 drafts a day of each kind. Access tokens last 1 hour, refresh tokens 60 days. Not tried with real accounts of hosted AI apps.
