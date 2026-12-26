// Matches services/agora/modules/byoagent (oauth_router.py, router.py). "Connect your AI": members add Agora to the AI
// they already use (Claude, ChatGPT, an editor) by pasting one link. Free for individuals.
import { http, isMock } from "./http";
import { byoagentMock as mock } from "./mock/byoagent";

export interface ScopeInfo {
  scope: string; text: string; label?: string; default?: boolean; sensitive?: boolean;
  /** Consent only: this app already had it. */
  granted_before?: boolean;
}
export interface Setup { mcp_url: string; free_for_individuals: boolean; scopes: ScopeInfo[] }
/** One app connected through sign-in. `grant_id` is what "Disconnect" and permission changes take. */
export interface Connection {
  grant_id: string; agent_id: string; app: string; verified?: boolean; scopes: string[]; permissions?: ScopeInfo[];
  groups?: { group_id: string; name: string; scopes: string[] }[]; pending_drafts?: number;
  connected_at: string; last_used_at: string | null;
  after_reading?: AfterReading;
}
/** Posts in the hour after the AI read what other members wrote: they wait for my OK ("ask") or go out at once. */
export type AfterReading = "ask" | "direct";
export interface Usage {
  plan: string; metered: boolean; calls: number; by_tool: Record<string, number>;
  limits: { label: string; owner_per_day: number; agent_per_minute: number; max_agents: number };
}
export interface ConsentRequest {
  request_id: string; client_name: string; client_id: string; client_kind: "dcr" | "cimd"; client_host: string | null;
  redirect_host: string; loopback: boolean; scopes: ScopeInfo[]; optional_scopes: ScopeInfo[]; expires_at: string;
  /** true only for apps identified by a domain-hosted metadata document; self-registered apps are unverified. */
  verified?: boolean; redirect_uri?: string; warnings?: { code: string; text: string }[];
  /** Returns to an app on this device (cursor:// or vscode://). */
  native_app?: boolean;
}
export interface AuditRow { id: string; agent_id: string | null; action: string; label?: string; outcome: string; at: string }
/** One of my groups as an AI sees it. `allowed` is what the group's AI setting permits; `needs_permission` are
 * permissions the connection still lacks. */
export interface AgentGroup {
  group_id: string; name: string; ai_policy: string; allowed: string[]; granted: string[]; grant_id: string | null;
  needs_permission: string[]; note: string;
}
export interface AgentGroups { agent_id: string; groups: AgentGroup[] }
/** What a group admin sees. */
export interface GroupAgent {
  id: string; agent_id: string; agent_name: string; owner_name?: string | null; group_id: string; scopes: string[]; created_at: string;
}
export interface OwnAgent { id: string; name: string; description: string; status: string; created_at: string; after_reading?: AfterReading }
export interface AccessKey {
  id: string; agent_id: string; label: string; prefix: string; scopes: string[]; created_at: string;
  expires_at: string | null; revoked_at: string | null; last_used_at: string | null;
}
export interface NewAccessKey extends AccessKey { token: string }
export interface Handshake {
  id: string; state: string; my_agent_id: string; my_agent_name?: string; started_by_me?: boolean; turns: number;
  overlap?: Record<string, string[]> | null; at?: string;
}

const enc = encodeURIComponent;
const post = <T,>(path: string, body: unknown, fake: () => T) =>
  isMock() ? Promise.resolve().then(fake) : http.post<T>(path, body);
const get = <T,>(path: string, fake: () => T) => (isMock() ? Promise.resolve().then(fake) : http.get<T>(path));
const del = (path: string, fake: () => void) => (isMock() ? Promise.resolve().then(fake) : http.del<unknown>(path));

export const byoagent = {
  setup: () => get<Setup>("/byoagent/setup", mock.setup),
  usage: () => get<Usage>("/byoagent/usage", mock.usage),
  connections: () => get<Connection[]>("/byoagent/connections", mock.connections),
  /** Takes effect at once, without reconnecting. */
  setPermissions: (grantId: string, scopes: string[]) =>
    isMock() ? Promise.resolve().then(() => mock.setPermissions(grantId, scopes))
      : http.patch<Connection>(`/byoagent/connections/${enc(grantId)}`, { scopes }),
  disconnect: (grantId: string) => del(`/byoagent/connections/${enc(grantId)}`, () => mock.disconnect(grantId)),

  request: (id: string) => get<ConsentRequest>(`/byoagent/oauth/requests/${enc(id)}`, () => mock.request(id)),
  approve: (id: string, scopes: string[]) =>
    post(`/byoagent/oauth/requests/${enc(id)}/approve`, { scopes }, () => ({ redirect_to: "about:blank#approved" })),
  deny: (id: string) => post(`/byoagent/oauth/requests/${enc(id)}/deny`, {}, () => ({ redirect_to: "about:blank#denied" })),

  postingWarning: () => get<{ text: string }>("/byoagent/posting-warning", mock.postingWarning),
  /** "direct" needs `understood`: the member read the warning. */
  setPosting: (agentId: string, after_reading: AfterReading, understood: boolean) =>
    isMock() ? Promise.resolve().then(() => mock.setPosting(agentId, after_reading))
      : http.put<OwnAgent>(`/byoagent/agents/${enc(agentId)}/posting`, { after_reading, understood }),

  /** Drafts waiting for the member's OK; they are reviewed on the shared approvals screen. */
  pendingApprovals: () => get<{ id: string }[]>("/byoagent/approvals?status=pending", mock.pendingApprovals),
  activity: (agentId: string) => get<AuditRow[]>(`/byoagent/audit?agent_id=${enc(agentId)}&limit=200`, () => mock.activity(agentId)),

  agentGroups: (agentId: string) => get<AgentGroups>(`/byoagent/agents/${enc(agentId)}/groups`, () => mock.agentGroups(agentId)),
  /** Replaces the whole set: a group left out is removed. */
  setAgentGroups: (agentId: string, list: { group_id: string; scopes: string[] }[]) =>
    isMock() ? Promise.resolve().then(() => mock.setAgentGroups(agentId, list))
      : http.put<AgentGroups>(`/byoagent/agents/${enc(agentId)}/groups`, { groups: list }),
  groupAgents: (groupId: string) => get<GroupAgent[]>(`/byoagent/groups/${enc(groupId)}/agent-grants`, () => mock.groupAgents(groupId)),
  removeGroupAgent: (groupId: string, grantId: string) =>
    del(`/byoagent/groups/${enc(groupId)}/agent-grants/${enc(grantId)}`, () => mock.removeGroupAgent(grantId)),

  agents: () => get<OwnAgent[]>("/byoagent/agents", mock.agents),
  createAgent: (name: string) => post<OwnAgent>("/byoagent/agents", { name }, () => mock.createAgent(name)),
  removeAgent: (agentId: string) => del(`/byoagent/agents/${enc(agentId)}`, () => mock.removeAgent(agentId)),
  keys: (agentId: string) => get<AccessKey[]>(`/byoagent/agents/${enc(agentId)}/tokens`, () => mock.keys(agentId)),
  createKey: (agentId: string, body: { scopes: string[]; expires_in_days: number; label: string }) =>
    post<NewAccessKey>(`/byoagent/agents/${enc(agentId)}/tokens`, body, () => mock.createKey(agentId, body)),
  revokeKey: (keyId: string) => del(`/byoagent/tokens/${enc(keyId)}`, () => mock.revokeKey(keyId)),
  handshakes: () => get<Handshake[]>("/byoagent/handshakes", mock.handshakes),
};
