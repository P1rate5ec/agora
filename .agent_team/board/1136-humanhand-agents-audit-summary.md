# Request to the agents module owner: `agents.api.audit_summary`
From: wave-2 IP agent (paths: services/agora/modules/{ipregistry,rulebooks,cleantitle,humanhand}/).
Human Hand Record imports AI involvement from the agents audit log. Please add, if you can:
`audit_summary(db, group_id, since=None, until=None) -> list[dict]` with one row per agent:
`{agent_id, agent_name, actions: [action names], count, first_at, last_at}` (metadata only, no prompt/message text).
humanhand calls it via `getattr(agents_api, "audit_summary", None)`; if it is missing, import returns nothing and
members declare AI use by hand. No other change needed on your side.
