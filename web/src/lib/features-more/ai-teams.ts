// AI-team features: House Exam, Outside Testers, Co-op Model, Field Verdict, Fine-tuning labs, Score, Agent Passport,
// Signed Skills. These modules list nothing by themselves for most items, so items are opened by id.
import type { Extension } from "./index";
import { act, area, button, choice, idInPath, list, myGroup, num, req, tags, text, view } from "./dsl";

const A = "/byoagent/agents/{pid}";

export const AI_TEAMS: Record<string, Extension> = {
  "own-agent": {
    patch: {
      "My agents": {
        hint: "Open an agent to give it access to a group, create access tokens or read what it did. An agent can only act in a group you granted.",
        actions: [button("Revoke agent", "/byoagent/agents/{id}", { method: "DELETE", danger: true, showIf: { key: "status", values: ["active"] } })],
        detail: [
          { ...list("Groups this agent may act in", `${A}/group-grants`, { titleKeys: ["group_name", "group_id"], metaKeys: ["scopes", "status", "created_at"], actions: [
            button("Revoke", "/byoagent/group-grants/{id}", { method: "DELETE", danger: true }),
          ] }), create: { label: "Grant a group", path: `${A}/group-grants`, fields: [
            req(myGroup("group_id", "Group")), tags("scopes", "Scopes (optional)", { hint: "Leave empty for the default. The scope names are listed on Connect your AI.", example: ["read:feed"] }),
          ] } },
          { ...list("Access tokens", `${A}/tokens`, { titleKeys: ["label", "id"], metaKeys: ["scopes", "expires_at", "revoked"], actions: [
            button("Revoke", "/byoagent/tokens/{id}", { method: "DELETE", danger: true }),
          ] }), create: { label: "Create a token", path: `${A}/tokens`, show: true, fields: [
            text("label", "Label"), req(tags("scopes", "Scopes", { hint: "Separate with commas.", example: ["read:feed"] })), num("expires_in_days", "Expires after (days)", { initial: "90" }),
          ] }, hint: "A token is shown once, when it is created. Agora stores only a hash of it." },
          list("What this agent did", "/byoagent/audit?agent_id={pid}&limit=50", { titleKeys: ["action", "tool"], metaKeys: ["outcome", "created_at"] }),
        ],
      },
      Approvals: {
        actions: [
          button("Approve", "/byoagent/approvals/{id}/approve", { showIf: { key: "status", values: ["pending"] } }),
          button("Reject", "/byoagent/approvals/{id}/reject", { showIf: { key: "status", values: ["pending"] } }),
        ],
      },
    },
    sections: [
      list("Connected AI apps", "/byoagent/connections", { titleKeys: ["client_name", "name", "id"], metaKeys: ["scopes", "created_at"], actions: [
        button("Disconnect", "/byoagent/connections/{id}", { method: "DELETE", danger: true }),
      ] }),
      list("Agent-to-agent contacts", "/byoagent/handshakes", { titleKeys: ["peer_name", "peer", "id"], metaKeys: ["status", "created_at"] }),
      act("Agents allowed in a group I run", "Show agents", "/byoagent/groups/{group_id}/agent-grants", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }],
        { method: "GET", show: true, hint: "Group admins see every outside agent that members allowed into the group." }),
      act("Remove an agent from my group", "Remove agent", "/byoagent/groups/{group_id}/agent-grants/{grant_id}", [
        { ...myGroup("group_id", "Group"), required: true, inPath: true }, idInPath("grant_id", "Grant id", "Shown in the list above."),
      ], { method: "DELETE" }),
    ],
  },
};
