// Mock of the byoagent routes (see ../byoagent.ts). State resets on reload or resetByoagentMock().
import type { AccessKey, AfterReading, AgentGroups, AuditRow, Connection, ConsentRequest, GroupAgent, Handshake, OwnAgent, ScopeInfo, Setup,
  Usage } from "../byoagent";

const scope = (s: string, label: string, text: string, on = true): ScopeInfo => ({ scope: s, label, text, default: on, sensitive: !on });
const GROUPS = [
  { group_id: "g_1", name: "Cryo lab", ai_policy: "post", allowed: ["read", "draft", "post"] },
  { group_id: "g_2", name: "Reading circle", ai_policy: "read", allowed: ["read", "draft"] },
  { group_id: "g_3", name: "Founders only", ai_policy: "humans_only", allowed: [] as string[] },
];
const SCOPES: ScopeInfo[] = [
  scope("people.search", "Find people", "Search public profiles to find people for you"),
  scope("groups.read", "Read chosen groups", "Read new messages in the groups you pick, from members who agreed to AI"),
  scope("profile.read", "Read your shared profile", "Read the profile fields you chose to share with AI"),
  scope("drafts.write", "Draft posts and answers", "Write posts, questions and answers for you to approve before they go out"),
  scope("connect.draft", "Draft connect requests", "Write connect requests for you to approve. It can never send them"),
  scope("groups.post", "Post in chosen groups", "Post AI-labelled messages, without asking you each time, in groups you pick that allow it. For an hour after it reads what other people wrote, its posts wait for your OK", false),
  scope("connections.read", "See your connections", "See who you are connected with (pen names only)", false),
];

const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();

function fresh() {
  return {
    n: 10,
    connections: [{ grant_id: "gr_1", agent_id: "ag_1", app: "Claude", scopes: ["people.search", "groups.read", "drafts.write"],
      connected_at: hoursAgo(400), last_used_at: hoursAgo(2), after_reading: "ask" }] as Connection[],
    agents: [{ id: "ag_1", name: "Claude", description: "", status: "active", created_at: hoursAgo(400), after_reading: "ask" }] as OwnAgent[],
    keys: [] as AccessKey[],
    grants: [] as { id: string; agent_id: string; group_id: string; scopes: string[] }[],
    activity: [
      { id: "au_2", agent_id: "ag_1", action: "call", label: "Read messages in a group", outcome: "ok", at: hoursAgo(2) },
      { id: "au_1", agent_id: "ag_1", action: "oauth.approved", label: "You allowed it to connect", outcome: "ok", at: hoursAgo(400) },
    ] as AuditRow[],
  };
}
let db = fresh();
export function resetByoagentMock(): void { db = fresh(); }
const next = (p: string) => `${p}_${db.n++}`;

export const byoagentMock = {
  setup: (): Setup => ({ mcp_url: "https://api.agora.example/mcp", free_for_individuals: true, scopes: SCOPES }),
  usage: (): Usage => ({ plan: "individual", metered: false, calls: 42, by_tool: { search_people: 30, whoami: 12 },
    limits: { label: "Free", owner_per_day: 2000, agent_per_minute: 30, max_agents: 10 } }),
  request: (id: string): ConsentRequest => ({
    request_id: id, client_name: "Claude", client_id: "cli_mock", client_kind: "dcr", client_host: null, redirect_host: "claude.ai",
    loopback: false, scopes: SCOPES.filter((s) => s.default), optional_scopes: SCOPES.filter((s) => !s.default),
    verified: false, redirect_uri: "https://claude.ai/api/mcp/auth_callback",
    warnings: [{ code: "unverified", text: "This app registered itself. Agora cannot confirm who made it or that its name is true." }],
    expires_at: new Date(Date.now() + 600_000).toISOString(),
  }),
  connections: () => db.connections.map((c) => ({ ...c })),
  setPermissions: (grantId: string, scopes: string[]): Connection => {
    db.connections = db.connections.map((c) => (c.grant_id === grantId ? { ...c, scopes } : c));
    return { ...db.connections.find((c) => c.grant_id === grantId)! };
  },
  disconnect: (grantId: string) => {
    const gone = db.connections.find((c) => c.grant_id === grantId);
    db.connections = db.connections.filter((c) => c.grant_id !== grantId);
    if (gone) byoagentMock.removeAgent(gone.agent_id);
  },
  postingWarning: () => ({ text: "If this AI posts without asking after reading other people's messages, a message someone else wrote could trick it into posting something you did not want, or into revealing something from another group." }),
  setPosting: (agentId: string, after_reading: AfterReading): OwnAgent => {
    db.connections = db.connections.map((c) => (c.agent_id === agentId ? { ...c, after_reading } : c));
    db.agents = db.agents.map((a) => (a.id === agentId ? { ...a, after_reading } : a));
    return db.agents.find((a) => a.id === agentId)!;
  },
  pendingApprovals: () => [{ id: "ap_1" }],
  activity: (agentId: string) => db.activity.filter((a) => a.agent_id === agentId),
  agentGroups: (agentId: string): AgentGroups => {
    const scopes = db.connections.find((c) => c.agent_id === agentId)?.scopes
      ?? db.keys.filter((k) => k.agent_id === agentId && !k.revoked_at).flatMap((k) => k.scopes);
    return { agent_id: agentId, groups: GROUPS.map((g) => {
      const have = db.grants.find((x) => x.agent_id === agentId && x.group_id === g.group_id);
      return { ...g, granted: have?.scopes ?? [], grant_id: have?.id ?? null, note: "",
        needs_permission: ["groups.read", "drafts.write", "groups.post"].filter((s) => !scopes.includes(s)) };
    }) };
  },
  setAgentGroups: (agentId: string, list: { group_id: string; scopes: string[] }[]): AgentGroups => {
    db.grants = [...db.grants.filter((g) => g.agent_id !== agentId),
      ...list.filter((g) => g.scopes.length).map((g) => ({ ...g, id: next("gg"), agent_id: agentId }))];
    return byoagentMock.agentGroups(agentId);
  },
  groupAgents: (groupId: string): GroupAgent[] => db.grants.filter((g) => g.group_id === groupId).map((g) => ({
    ...g, agent_name: db.agents.find((a) => a.id === g.agent_id)?.name ?? "AI", owner_name: "quiet-heron",
    created_at: hoursAgo(5),
  })),
  removeGroupAgent: (grantId: string) => { db.grants = db.grants.filter((g) => g.id !== grantId); },
  agents: () => db.agents.map((a) => ({ ...a })),
  createAgent: (name: string): OwnAgent => {
    const a = { id: next("ag"), name, description: "", status: "active", after_reading: "ask" as const, created_at: new Date().toISOString() };
    db.agents = [a, ...db.agents];
    return a;
  },
  removeAgent: (agentId: string) => {
    db.agents = db.agents.map((a) => (a.id === agentId ? { ...a, status: "revoked" } : a));
    db.keys = db.keys.filter((k) => k.agent_id !== agentId);
    db.grants = db.grants.filter((g) => g.agent_id !== agentId);
  },
  keys: (agentId: string) => db.keys.filter((k) => k.agent_id === agentId),
  createKey: (agentId: string, body: { scopes: string[]; expires_in_days: number; label: string }) => {
    const k: AccessKey = { id: next("tok"), agent_id: agentId, label: body.label, prefix: "agt_mock", scopes: body.scopes,
      created_at: new Date().toISOString(), expires_at: new Date(Date.now() + body.expires_in_days * 86_400_000).toISOString(),
      revoked_at: null, last_used_at: null };
    db.keys = [k, ...db.keys];
    return { ...k, token: "agt_mock_example_key_shown_once" };
  },
  revokeKey: (keyId: string) => { db.keys = db.keys.map((k) => (k.id === keyId ? { ...k, revoked_at: new Date().toISOString() } : k)); },
  handshakes: (): Handshake[] => [],
};
