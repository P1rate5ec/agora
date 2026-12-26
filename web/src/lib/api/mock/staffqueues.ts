/** Mock of the staff queues of feature modules and of escrow (staff_routes.py). Like the server, a queue of a module
 * that is switched off answers 404. */
import { mockFeatures } from "./features";

type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();

const seed = () => {
  const head = { rail: "card", currency: "USD", fee_bps: 300, buyer_id: "u_lin", seller_id: "u_grace", you_are_part: false,
    people: { u_lin: { name: "Lin Haoran" }, u_grace: { name: "Grace Lindqvist" }, u_ada: { name: "Ada Okafor" } } };
  return {
    held: [{ ...head, deal_id: "deal_h1", total_minor: 50000, problems: ["amount differs from the deal"], received_minor: 45000, received_currency: "USD", held_at: ago(6) }] as Obj[],
    disputes: [{ ...head, deal_id: "deal_d1", dispute_id: "dis_1", total_minor: 120000, via: "local", local: true, mediator_id: null, needs_split: false, undecided_minor: 80000, opened_at: ago(20) },
      { ...head, deal_id: "deal_d3", dispute_id: "dis_3", total_minor: 36000, via: "arbiter", local: true, mediator_id: null, needs_split: false, undecided_minor: 36000, opened_at: ago(30), arbiter_waits: true, decide_by: ago(-300) },
      { ...head, deal_id: "deal_d2", dispute_id: "dis_2", total_minor: 30000, buyer_id: "u_ada", via: "governance", local: false, mediator_id: null, needs_split: true, undecided_minor: 30000, opened_at: ago(90), you_are_part: true }] as Obj[],
    payouts: [{ ...head, deal_id: "deal_p1", milestone_id: "ms_p1", total_minor: 20000, position: 0, amount_minor: 20000, state: "payout_failed", escalated: true, moves: [{ op: "release", amount_minor: 19400, status: "failed", attempt: 5 }], since: ago(3) }] as Obj[],
    refunds: [{ ...head, deal_id: "deal_r1", refund_id: "ref_1", total_minor: 15000, amount_minor: 15000, attempt: 1, since: ago(11) }] as Obj[],
    fees: [{ id: "fee_1", deal_id: "deal_x1", milestone_id: "ms_x1", seller_id: "u_grace", seller_name: "Grace Lindqvist", amount_minor: 1200, currency: "USD", status: "due", mode: "invoice", invoice_ref: null, note: null, at: ago(30), changed_at: null },
      { id: "fee_2", deal_id: "deal_x2", milestone_id: "ms_x2", seller_id: "u_lin", seller_name: "Lin Haoran", amount_minor: 450, currency: "EUR", status: "invoiced", mode: "invoice", invoice_ref: "2027-014", note: null, at: ago(200), changed_at: ago(90) }] as Obj[],
    orgs: [{ slug: "mycelia-labs", name: "Mycelia Labs", kind: "startup", tagline: "Fungal networks as living sensors.", website: "", plan: "startup_free", verified: false, status: "active", created_by: "u_sofia", created_at: ago(70) }] as Obj[],
    plans: [{ id: "pr_1", slug: "mycelia-labs", name: "Mycelia Labs", current_plan: "startup_free", plan: "startup_plus", cycle: "monthly", requested_by: "u_sofia", created_at: ago(9) }] as Obj[],
    favors: [{ id: "fv_1", user_id: "u_lin", kind: "offer", category: "lab_work", title: "Help moving a freezer", description: "Two people, one afternoon.", hours: 3, region: "Toronto", review_reasons: ["physical_risk"] }] as Obj[],
    folklore: [{ id: "fo_1", scope_kind: "field", scope_name: "Mathematics", text: "Referees read the figures first.", status: "hidden", reports: 3, reasons: ["other"] }] as Obj[],
    desks: [{ id: "fd_1", slug: "bloom-timing", title: "Bloom timing under warming", authors: [], doi: "10.1000/example", arxiv_id: null, owner_id: "u_ada", status: "pending", verified: false, report_count: 1, takedown_reason: "" }] as Obj[],
    deskQ: [{ id: "dq_1", desk_id: "fd_1", desk_title: "Bloom timing under warming", text: "Which sites were left out?", answer: "Two with broken sensors.", report_count: 2 }] as Obj[],
    proam: [{ id: "pa_1", requester_id: "u_sofia", title: "Record frog calls at night", kind: "observation", specs: "Ten minutes per evening near a pond.", region: "Ontario", required_equipment: ["phone"], safety_notes: "Stay on the path.", review_reasons: ["night_work"] }] as Obj[],
    surveys: [{ id: "sv_r1", title: "Lab habits", description: "", status: "paused", reports: 5, questions: [{}, {}], sponsored: false }] as Obj[],
    tickles: [{ target: "canon", target_id: "c_r1", reports: 2, reason: "harassment", text: "The old mayor is a crook and everybody in town knows it.", visibility: "private", author_id: "u_lin", created_at: ago(30) },
      { target: "evidence", target_id: "ev_r1", reports: 1, reason: "spam", text: "Buy telescopes here https://example.org/shop", visibility: "public", author_id: "u_sofia", created_at: ago(5) }] as Obj[],
    records: [{ id: "si_r1", topic: "Does the new buffer cut the noise?", reports: 1, words: ["The new buffer halves the noise", "At least 40% less noise"] }] as Obj[],
    skills: [{ version_id: "sk_1", name: "Plot checker", version: "1.2.0", description: "Checks axis labels.", installs: 14, status: "active" }] as Obj[],
    hooks: [{ id: "wh_1", provider: "stripe", kind: "topup", raw_type: "checkout.session.completed", checkout_id: "co_1", amount_minor: 2500, currency: "cad", status: "dead", attempts: 5, last_error: "no matching payment", received_at: ago(4) },
      { id: "wh_2", provider: "btcpay", kind: "paid", raw_type: "InvoiceSettled", checkout_id: "co_2", amount_minor: 1800, currency: "usd", detail: "", status: "held", attempts: 1, last_error: "amount_mismatch", received_at: ago(7) },
      { id: "wh_3", provider: "stripe", kind: "refund_failed", raw_type: "refund.failed", checkout_id: "co_3", amount_minor: 500, currency: "cad", detail: "", status: "held", attempts: 1, last_error: "refund_failed", received_at: ago(2), choices: ["retry", "paid_by_hand"] }] as Obj[],
    tasks: [{ id: "ot_1", workspace_id: "ws_1", action: "create", details: { region: "yto", plan: "small" } }] as Obj[],
    care: [{ id: "ws_9", group_id: "g_old", provider: "manual", state: "running", since: ago(50), nobody_left: true }] as Obj[],
    labs: [{ id: "lab_1", name: "Biology lab", field: "Cell biology", capacity: 3, staff: [] }] as Obj[],
    journals: [{ id: "jo_1", name: "Agora Letters", field: "Ecology", issn: "pending", status: "setup", activation_problems: ["needs an editor in chief"], board: [] }] as Obj[],
    models: [{ id: "vm_1", label: "Model A", vendor: "Example Lab", zero_retention: true, active: true }] as Obj[],
    budget: { daily_tokens: 200000, monthly_tokens: 3000000, daily_usd: 2, monthly_usd: 30 } as Obj,
  };
};
let st = seed();
export function resetStaffqueues(): void { st = seed(); }

type Key = Exclude<keyof ReturnType<typeof seed>, "budget">;
/** Lists: path -> the seeded rows (optionally only those a filter keeps). */
const LISTS: Record<string, { key: Key; keep?: (x: Obj, q: Obj) => boolean; wrap?: (rows: Obj[]) => unknown }> = {
  "/business/admin/orgs": { key: "orgs", keep: (x, q) => q.show === "all" || (q.show === "suspended" ? x.status === "suspended" : !x.verified && x.status !== "suspended") },
  "/business/admin/plan-requests": { key: "plans" },
  "/favorloops/review": { key: "favors" },
  "/folklore/admin/statements": { key: "folklore", keep: (x, q) => x.status === q.status },
  "/frontdesk/staff/desks": { key: "desks", keep: (x, q) => (q.show === "taken_down" ? x.status === "taken_down" : x.status !== "taken_down" && (q.show === "reported" ? Number(x.report_count) > 0 : !x.verified)) },
  "/frontdesk/staff/questions": { key: "deskQ" },
  "/proam/review-queue": { key: "proam" },
  "/surveys/moderation/queue": { key: "surveys" },
  "/tickles/moderation/queue": { key: "tickles" },
  "/settleit/moderation/reported": { key: "records" },
  "/signedskills/skills": { key: "skills" },
  "/payments/admin/webhooks": { key: "hooks", keep: (x, q) => x.status === q.status },
  "/workspaces/admin/operator-tasks": { key: "tasks", wrap: (tasks) => ({ tasks }) },
  "/workspaces/admin/attention": { key: "care", wrap: (workspaces) => ({ workspaces }) },
  "/ftlabs/labs": { key: "labs" },
  "/publishing/admin/journals": { key: "journals" },
  "/fieldverdict/admin/models": { key: "models", wrap: (models) => ({ models, fields: [{ field: "Ecology", active_questions: 4 }] }) },
};
/** Decisions that take one row off its list. */
const CLOSES: [RegExp, Key, string][] = [
  [/^\/favorloops\/review\/([^/]+)$/, "favors", "id"], [/^\/proam\/review-queue\/([^/]+)$/, "proam", "id"], [/^\/surveys\/([^/]+)\/moderate$/, "surveys", "id"],
  [/^\/settleit\/moderation\/([^/]+)$/, "records", "id"], [/^\/business\/admin\/plan-requests\/([^/]+)\/reject$/, "plans", "id"],
  [/^\/frontdesk\/desks\/[^/]+\/questions\/([^/]+)\/hide$/, "deskQ", "id"], [/^\/signedskills\/versions\/([^/]+)\/revoke$/, "skills", "version_id"],
  [/^\/payments\/admin\/webhooks\/([^/]+)\/(?:retry|resolve)$/, "hooks", "id"], [/^\/workspaces\/admin\/operator-tasks\/([^/]+)\/complete$/, "tasks", "id"],
  [/^\/workspaces\/admin\/workspaces\/([^/]+)\/end$/, "care", "id"],
  [/^\/escrow\/deals\/([^/]+)\/funding-review$/, "held", "deal_id"], [/^\/escrow\/disputes\/([^/]+)\/(?:resolve|apply-split)$/, "disputes", "dispute_id"],
  [/^\/escrow\/staff\/refunds\/([^/]+)$/, "refunds", "refund_id"],
  [/^\/escrow\/deals\/[^/]+\/milestones\/([^/]+)\/retry-payout$/, "payouts", "milestone_id"],
];
/** Decisions that change one row. */
const CHANGES: [RegExp, Key, string, (b: Obj) => Obj][] = [
  [/^\/folklore\/admin\/statements\/([^/]+)$/, "folklore", "id", (b) => ({ status: b.action === "takedown" ? "taken_down" : "active" })],
  [/^\/frontdesk\/desks\/([^/]+)\/verify$/, "desks", "id", () => ({ verified: true, status: "open" })],
  [/^\/frontdesk\/desks\/([^/]+)\/takedown$/, "desks", "id", (b) => ({ status: "taken_down", takedown_reason: b.reason })],
  [/^\/frontdesk\/desks\/([^/]+)\/restore$/, "desks", "id", () => ({ status: "pending", takedown_reason: "", report_count: 0 })],
  [/^\/publishing\/journals\/([^/]+)\/activate$/, "journals", "id", (b) => ({ status: "active", issn: b.issn ?? "pending" })],
  [/^\/business\/admin\/orgs\/([^/]+)\/status$/, "orgs", "slug", ({ verified, status }) => ({ ...(verified === undefined ? {} : { verified }), ...(status ? { status } : {}) })],
  [/^\/escrow\/staff\/fees\/([^/]+)$/, "fees", "id", (b) => ({ status: b.status, ...(b.invoice_ref ? { invoice_ref: b.invoice_ref } : {}), ...(b.note ? { note: b.note } : {}) })],
  [/^\/escrow\/disputes\/([^/]+)\/mediator$/, "disputes", "dispute_id", (b) => ({ mediator_id: b.mediator_id })],
];
const JOBS = /^\/(anomaly\/jobs\/find-matches|coldread\/maintenance|favorloops\/run|folklore\/admin\/maintenance|paperrooms\/clubs\/run-due|raceradar\/admin\/run-daily|workspaces\/admin\/tick|workspaces\/mesh\/policy\/sync)$/;

function route(method: string, path: string, b: Obj, q: Obj): Res {
  const list = method === "GET" ? LISTS[path] : undefined;
  if (list) {
    const rows = st[list.key].filter((x) => !list.keep || list.keep(x, q));
    return ok(list.wrap ? list.wrap(rows) : rows);
  }
  if (method === "GET" && path === "/escrow/staff/queue") return ok({ held: st.held, disputes: st.disputes, payouts: st.payouts, refunds: st.refunds });
  if (method === "GET" && path === "/escrow/staff/fees") {
    const kinds = [...new Set(st.fees.map((f) => `${f.currency}|${f.status}`))];
    return ok({ lines: st.fees.filter((f) => !q.status || f.status === q.status), totals: kinds.map((k) => { const [currency, status] = k.split("|"); const x = st.fees.filter((f) => f.currency === currency && f.status === status);
      return { currency, status, count: x.length, amount_minor: x.reduce((s, f) => s + Number(f.amount_minor), 0) }; }) });
  }
  if (method === "GET" && path === "/escrow/disputes/mine") return ok([]);
  let m = method === "GET" ? /^\/escrow\/staff\/disputes\/([^/]+)$/.exec(path) : null;
  if (m) {
    const d = st.disputes.find((x) => x.dispute_id === m![1]);
    return d ? ok({ ...d, title: "Re-analyse the soil core dataset", statement: "The second report never arrived.", opened_by: d.buyer_id, deliverable: "R notebook and report",
      notes: [{ role: "buyer", text: "The second report never arrived.", file_hashes: [], yours: false, at: ago(20) }, { role: "seller", text: "It was sent on Monday, see the fingerprint.", file_hashes: ["9f2c1c0e7a5b4d3f8e6a7b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e"], yours: false, at: ago(18) }],
      milestones: [{ position: 0, description: "Data cleaning", amount_minor: 40000, state: "released" }, { position: 1, description: "Final analysis", amount_minor: 80000, state: "delivered", delivery_note: "Final report", files: [] }] }) : err(404, "dispute not found");
  }
  m = /^\/agents\/budgets\/(owner|group|system)\/([^/]+)$/.exec(path);
  if (m && method === "GET") return ok({ budget: st.budget, used: { day: { tokens: 1200, usd: 0.02 }, month: { tokens: 48000, usd: 0.61 } } });
  if (m && method === "PUT") return ok((st.budget = { ...st.budget, ...b }));
  const vm = /^\/fieldverdict\/admin\/models\/([^/]+)$/.exec(path);
  if (vm && method === "PATCH") { st.models = st.models.map((m) => (m.id === vm[1] ? { ...m, ...b } : m)); return ok(st.models.find((m) => m.id === vm[1]) ?? b); }
  if (method !== "POST") return { hit: false };
  if (JOBS.test(path)) return ok({});
  for (const [re, key, id] of CLOSES) {
    const x = re.exec(path);
    if (!x) continue;
    const row = st[key].find((r) => r[id] === x[1]);
    if (!row) return key === "surveys" ? { hit: false } : err(404, "not found");
    st[key] = st[key].filter((r) => r !== row);
    return ok(key === "hooks" ? { ...row, status: "processed" } : row);
  }
  for (const [re, key, id, change] of CHANGES) {
    const x = re.exec(path);
    const row = x && st[key].find((r) => r[id] === x[1]);
    if (row) return ok(Object.assign(row, change(b)));
  }
  if (/^\/business\/admin\/orgs\/[^/]+\/plan$/.test(path)) { st.plans = []; return ok({ plan: b.plan }); }
  if (/^\/tickles\/moderation\/(keep|remove)$/.test(path)) { st.tickles = st.tickles.filter((x) => x.target_id !== b.target_id); return ok({}); }
  if (path === "/publishing/journals") { const j = { id: `jo_${st.journals.length + 1}`, issn: "pending", status: "setup", activation_problems: ["needs an editor in chief"], board: [], ...b }; st.journals = [...st.journals, j]; return ok(j); }
  if (path === "/ftlabs/labs") { const l = { id: `lab_${st.labs.length + 1}`, staff: [], ...b }; st.labs = [...st.labs, l]; return ok(l); }
  m = /^\/(publishing\/journals|ftlabs\/labs)\/([^/]+)\/(board|staff)$/.exec(path);
  if (m) {
    const row = (m[3] === "board" ? st.journals : st.labs).find((r) => r.id === m![2]);
    if (!row) return err(404, "not found");
    row[m[3]!] = [...(row[m[3]!] as Obj[]), b];
    if (m[3] === "board" && b.role === "editor_in_chief") row.activation_problems = [];
    return ok(row);
  }
  if (path === "/fieldverdict/admin/models") { const v = { id: `vm_${st.models.length + 1}`, active: true, ...b }; st.models = [...st.models, v]; return ok(v); }
  if (/^\/fieldverdict\/admin\/fields\/[^/]+\/collect$/.test(path)) return ok({ answers_created: 4 });
  if (path === "/fieldverdict/admin/rotate") return ok({ retired: 1 });
  if (path === "/workspaces/pool/grant") return ok({ ok: true });
  return { hit: false };
}

export function staffqueuesMock(method: string, path: string, body: unknown, _me: string, query: Obj = {}): Res {
  const mod = path.split("/")[1] ?? "";
  // Checked before `route`, so an action on a switched-off feature changes nothing. Escrow's member screens are shown
  // in mock mode without the switch, so only its staff paths follow it.
  const staffPath = path in LISTS || /\/(admin|staff|review-queue|review|moderation)\//.test(path);
  if (staffPath && !["agents", "account", "moderation"].includes(mod) && !(mod in mockFeatures().modules)) {
    const memberList = path === "/ftlabs/labs" || path === "/signedskills/skills"; // the member tools use these as well
    return !memberList && (LISTS[path] || path.startsWith("/escrow/staff/")) ? err(404, "Not found") : { hit: false };
  }
  return route(method, path, (body ?? {}) as Obj, query);
}
