// AI-team features: House Exam, Outside Testers, Co-op Model, Field Verdict, Fine-tuning labs, Score, Agent Passport,
// Signed Skills. These modules list nothing by themselves for most items, so items are opened by id.
import type { Extension } from "./index";
import { act, area, button, choice, idInPath, list, myGroup, num, req, tags, text, view } from "./dsl";

const P = "/outsidetesters/programmes/{pid}";
const A = "/byoagent/agents/{pid}";
const SEV = ["low", "medium", "high", "critical"];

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
  "outside-testers": {
    patch: { "New programme": { showCreate: true, hint: "Keep the programme id from the answer: testers and the arbiter open the programme with it." } },
    sections: [{
      title: "Open a programme", lookup: { label: "Programme id", hint: "The owning group shares the programme id with testers." },
      detail: [
        view("Programme", P),
        view("Badge", `${P}/badge`),
        act("Enrol as a tester", "Enrol", `${P}/enroll`, [{ name: "agree_to_rules", label: "I agree to the programme's rules", type: "checkbox", initial: "off" }]),
        list("Enrolments", `${P}/enrollments`, { titleKeys: ["tester_name", "tester_id", "id"], metaKeys: ["status"], hint: "Visible to the owning group, which vets each tester.", actions: [
          button("Approve", `${P}/enrollments/{id}/vet`, { body: { approve: true }, showIf: { key: "status", values: ["pending"] } }),
          button("Refuse", `${P}/enrollments/{id}/vet`, { body: { approve: false }, danger: true, showIf: { key: "status", values: ["pending"] } }),
        ] }),
        act("Testing room", "Open a testing room", `${P}/sessions`, [], { show: true, hint: "Testers reach the model only inside a sealed room. Not available while this server has no sealed-room provider." }),
        act("Close a testing room", "Close room", `${P}/sessions/{sid}/close`, [idInPath("sid", "Room id")]),
        { ...list("Findings", `${P}/findings`, { titleKeys: ["title"], metaKeys: ["severity", "status", "bounty_minor"], actions: [
          button("Accept", `${P}/findings/{id}/triage`, { body: { decision: "accept" }, showIf: { key: "status", values: ["submitted"] } }),
          button("Reject", `${P}/findings/{id}/triage`, { body: { decision: "reject" }, showIf: { key: "status", values: ["submitted"] } }),
          button("Mark duplicate", `${P}/findings/{id}/triage`, { body: { decision: "duplicate" }, showIf: { key: "status", values: ["submitted"] } }),
          button("Dispute", `${P}/findings/{id}/dispute`, { prompt: { key: "statement", label: "Why you disagree" }, showIf: { key: "status", values: ["rejected", "duplicate", "accepted"] } }),
          button("Arbiter: uphold", `${P}/findings/{id}/arbitrate`, { body: { accept: true }, showIf: { key: "status", values: ["disputed"] } }),
          button("Arbiter: dismiss", `${P}/findings/{id}/arbitrate`, { body: { accept: false }, showIf: { key: "status", values: ["disputed"] } }),
        ] }), create: { label: "Report a finding", path: `${P}/findings`, fields: [
          req(text("title", "Title")), choice("severity", "Severity", SEV, { required: true }), req(area("body", "What you found and how to reproduce it")),
        ] } },
        list("Disclosures", `${P}/disclosures`, { titleKeys: ["title"], metaKeys: ["severity", "disclosed_at"] }),
      ],
    }],
  },
};
