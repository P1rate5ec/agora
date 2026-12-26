/** In-memory mock of /v1/governance (charters, votes, disputes) and of the Dead ends board under /v1/feed. */
import type { Charter, GovDispute, MediatorNote, Proposal, Rules, Template } from "../governance";
import type { DeadEnd } from "../deadends";

import { mockWorkspaces } from "./workspaces";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
const HOUR = 3_600_000;
const at = (hours: number) => new Date(Date.now() + hours * HOUR).toISOString();
const ok = (out: unknown): Result => ({ hit: true, out });
const no = (status: number, error: string): Result => ({ hit: true, status, error });

const RULES: Record<Template, Rules> = {
  standard: { quorum: 0.5, threshold: "simple", duration_hours: 72, membership: "New members are admitted by group vote.",
    credit: "Credit follows the contribution ledger; authorship order is set in the collaboration agreement.", money: "Spending from the group wallet needs a vote." },
  small_team: { quorum: 1, threshold: "unanimous", duration_hours: 48, membership: "All members must agree to admit someone.", credit: "Credit follows the contribution ledger.",
    money: "All spending needs everyone's agreement." },
  open_community: { quorum: 0.25, threshold: "two_thirds", duration_hours: 168, membership: "Members are admitted by a two-thirds vote.", credit: "Credit follows the contribution ledger.",
    money: "Spending needs a two-thirds vote." },
};

interface State { charters: Record<string, Charter>; proposals: Proposal[]; disputes: GovDispute[]; notes: Record<string, MediatorNote[]>; deadends: DeadEnd[]; n: number }
let s: State;
export function resetGovernance(): void {
  const base = { payload: {}, rules: { quorum: 0.5, threshold: "simple" as const } };
  const dispute = { step: 2, money: false, group_id: "g_bayes", proposal_id: "gv_d", mediator_assigned: true, resolution: null, responses: {}, outcome: null, you_mediate: false };
  s = {
    charters: { g_plankton: { group_id: "g_plankton", version: 1, template: "small_team", rules: RULES.small_team, adopted: true, adopted_by: "u_kwame" } },
    proposals: [
      { ...base, id: "gv_1", group_id: "g_bayes", proposer_id: "u_lin", action: "custom", title: "Shall we read the hierarchical models book next month?", status: "open", closes_at: at(41), result: null, my_vote: null },
      { ...base, id: "gv_2", group_id: "g_bayes", proposer_id: "u_ada", action: "admit_member", payload: { user_id: "u_sofia" }, title: "Let Sofía Ramírez join the group", status: "passed", closes_at: at(-24 * 12),
        result: { yes: 2, no: 0, abstain: 1, eligible: 3, voted: 3, quorum_met: true, passed: true }, handler_result: { admitted: "u_sofia" }, my_vote: "yes" },
      { ...base, id: "gv_3", group_id: "g_bayes", proposer_id: "u_sofia", action: "custom", title: "Move the meeting to Mondays?", status: "no_quorum", closes_at: at(-24 * 30),
        result: { yes: 1, no: 0, abstain: 0, eligible: 3, voted: 1, quorum_met: false, passed: false }, my_vote: null },
    ],
    disputes: [
      { ...dispute, id: "gd_1", subject_kind: "authorship", subject_id: "The bloom timing paper", parties: ["u_ada", "u_lin"], status: "mediation",
        statement: "I wrote the sampler and the methods section and am listed fourth. I think that should be second.",
        resolution: "Lin moves to second author. Ada stays first and corresponding author, and the contribution statement names who wrote the sampler." },
      { ...dispute, id: "gd_2", group_id: "g_other", subject_kind: "contribution", subject_id: "Field data from 2024", parties: ["u_kwame", "u_sofia"], status: "mediation", you_mediate: true,
        statement: "Half of the samples were collected before the project started. Are they part of it?" },
    ],
    notes: { gd_2: [] },
    deadends: [
      { id: "de_1", author_id: "u_lin", title: "Dye tracing in clay soil", body: "The dye bound to the clay within an hour. We saw the first 10 cm and nothing below. A salt tracer worked.", methods: ["dye tracing", "soil columns"], visibility: "public", created_at: at(-24 * 3) },
      { id: "de_2", author_id: "u_ada", title: "Coarse grids hide the bloom front", body: "At 4 km the front disappears, whatever the scheme. Do not trust a null result above 2 km.", methods: ["numerical models"], visibility: "private", created_at: at(-24 * 20) },
    ],
    n: 0,
  };
}
resetGovernance();

export function governanceMock(method: string, full: string, body: unknown, me: string, query: Record<string, unknown> = {}): Result {
  const path = full.split("?")[0]!;
  const b = (body ?? {}) as Record<string, unknown>;
  const is = (m: string, re: RegExp) => (m === method ? re.exec(path) : null);
  let m: RegExpExecArray | null;
  if ((m = is("GET", /^\/governance\/groups\/([^/]+)\/charter$/))) return ok(s.charters[m[1]!] ?? { group_id: m[1], version: 0, template: "default", rules: RULES.standard, adopted: false });
  if ((m = is("POST", /^\/governance\/groups\/([^/]+)\/charter$/))) {
    if (s.charters[m[1]!]) return no(409, "this group already has a charter; propose a change_charter vote");
    const t = b.template as Template;
    return ok(s.charters[m[1]!] = { group_id: m[1]!, version: 1, template: t, rules: RULES[t], adopted: true, adopted_by: me });
  }
  if ((m = is("GET", /^\/governance\/groups\/([^/]+)\/proposals$/))) return ok([...(mockWorkspaces().votes as unknown as Proposal[]), ...s.proposals].filter((p) => p.group_id === m![1]));
  if ((m = is("POST", /^\/governance\/groups\/([^/]+)\/proposals$/))) {
    const p: Proposal = { id: `gv_new_${++s.n}`, group_id: m[1]!, proposer_id: me, action: String(b.action), payload: b.payload as Record<string, unknown>, title: String(b.title), status: "open",
      rules: { quorum: 0.5, threshold: "simple" }, closes_at: at(72), result: null, my_vote: null };
    s.proposals = [p, ...s.proposals];
    return ok(p);
  }
  if ((m = is("POST", /^\/governance\/proposals\/(gv_[^/]+)\/vote$/))) {
    const p = s.proposals.find((x) => x.id === m![1]);
    if (!p) return no(404, "proposal not found");
    if (p.my_vote) return no(409, "you already voted");
    p.my_vote = b.choice as Proposal["my_vote"];
    return ok({ proposal_id: p.id, choice: p.my_vote });
  }
  if (is("GET", /^\/governance\/disputes$/)) return ok(s.disputes);
  if (is("POST", /^\/governance\/disputes$/)) {
    const d: GovDispute = { id: `gd_new_${++s.n}`, subject_kind: String(b.subject_kind), subject_id: String(b.subject_id), parties: [...(b.parties as string[]), me], statement: String(b.statement), step: 1,
      status: "group_vote", money: false, group_id: String(b.group_id), proposal_id: null, mediator_assigned: false, resolution: null, responses: {}, outcome: null, you_mediate: false };
    s.disputes = [d, ...s.disputes];
    return ok(d);
  }
  if ((m = /^\/governance\/disputes\/([^/]+)\/(notes|resolution|respond)$/.exec(path))) {
    const d = s.disputes.find((x) => x.id === m![1]);
    if (!d) return no(404, "dispute not found");
    if (m[2] === "notes") {
      const list = s.notes[d.id] ??= [];
      if (method === "POST") list.push({ id: `n${++s.n}`, note: String(b.note), created_at: at(0) });
      return ok(method === "POST" ? { ok: true } : list);
    }
    if (m[2] === "resolution") Object.assign(d, { resolution: String(b.resolution), responses: {} });
    else {
      d.responses = { ...d.responses, [me]: b.accept ? "accept" : "reject" };
      if (!b.accept) Object.assign(d, { status: "unresolved", outcome: "no_agreement" });
      else if (d.parties.every((p) => d.responses[p] === "accept")) Object.assign(d, { status: "resolved", outcome: "mediation" });
    }
    return ok(d);
  }
  if (is("PUT", /^\/governance\/mediators\/me$/)) return ok({ user_id: me, active: b.active });
  if (is("GET", /^\/feed\/dead-ends$/)) {
    const words = String(query.q ?? new URLSearchParams(full.split("?")[1]).get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    return ok({ items: s.deadends.filter((d) => words.every((w) => `${d.title} ${d.body} ${d.methods.join(" ")}`.toLowerCase().includes(w))) });
  }
  if (is("POST", /^\/feed\/dead-ends$/)) {
    const d = { ...(b as unknown as DeadEnd), id: `de_new_${++s.n}`, author_id: me, created_at: at(0) };
    s.deadends = [d, ...s.deadends];
    return ok(d);
  }
  if ((m = /^\/feed\/dead-ends\/([^/]+)$/.exec(path))) {
    const d = s.deadends.find((x) => x.id === m![1]);
    if (!d) return no(404, "not found");
    if (method === "DELETE") s.deadends = s.deadends.filter((x) => x !== d);
    if (method === "PATCH") Object.assign(d, b);
    return ok(method === "DELETE" ? { ok: true } : d);
  }
  return { hit: false };
}
