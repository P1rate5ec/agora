/** In-memory mock of /v1/passport. The "signature" is a plain checksum: enough to show a changed copy being caught. */
type Obj = Record<string, unknown>;
type R = { hit: boolean; out?: unknown; status?: number; error?: string };
const HOUR = 3600_000;
const at = (h: number) => new Date(Date.now() + h * HOUR).toISOString();
const ok = (out: unknown): R => ({ hit: true, out });
const err = (status: number, error: string): R => ({ hit: true, status, error });
const NOTICE = "A card of what outside agents may ask for. It is not a contract; Agora holds no money. Paid requests go through escrow.";
const DEALS: [string, string][] = [["analysis", "Deals for data analysis"], ["dataset", "Deals for datasets"], ["hire", "Deals to hire someone"],
  ["replication_bounty", "Deals for replication bounties"], ["workspace", "Deals for workspaces"], ["other", "Other deals"]];
const SECOND = { value: "secondopinion", label: "Paid expert answers (Second Opinion)" };
const purposeLabel = (p: string) => (p === SECOND.value ? SECOND.label : DEALS.find(([k]) => p.startsWith(`escrow:${k}:`))?.[1] ?? p);
const PEOPLE: Record<string, string> = { u_lin: "Lin Haoran", u_grace: "Grace Lindqvist" };

interface MockAgent {
  agent_id: string; name: string; kind: string; status: string; passport_state: string; created_at: string; owner_display: string; share_url: string;
  validFrom: number; allowance: Obj | null; can: string[]; scopes: string[]; tests: Obj[]; groups: Obj[];
}
function seed() {
  const agents: MockAgent[] = [
    { agent_id: "ag_scout", name: "Scout", kind: "outside", status: "active", passport_state: "shared", created_at: at(-900), owner_display: "name", validFrom: 0,
      share_url: "http://localhost:8000/v1/passport/ag_scout?format=html", scopes: ["groups.post", "groups.read", "terms.read"],
      can: ["post in the groups its owner chose, marked as AI", "read the groups its owner chose", "read published terms"],
      groups: [{ group_id: "g_bayes", name: "Bayesian ecology" }],
      tests: [{ kind: "house_exam", name: "Statistics basics", result: "pass", evidence_ref: "", agent_version: "2026-11", at: at(-200) }],
      allowance: { per_tx_minor: 2500, per_day_minor: 5000, per_month_minor: 20000, currency: "USD", enabled: true, purposes: ["escrow:dataset:USD", "secondopinion"], counterparties: null } },
    { agent_id: "ag_helper", name: "Ada's helper", kind: "agora", status: "active", passport_state: "shared", created_at: at(-400), owner_display: "name", validFrom: 0,
      share_url: "http://localhost:8000/v1/passport/ag_helper?format=html", scopes: [], can: [], groups: [], tests: [], allowance: null },
  ];
  const spends: Record<string, Obj[]> = { ag_scout: [
    { id: "sp_1", amount_minor: 1500, currency: "USD", purpose: "escrow:dataset:USD", purpose_label: "Deals for datasets", to_name: "Lin Haoran", at: at(0),
      approved_by_you: false, released: false, released_at: null, counts_today: true, counts_this_month: true }] };
  const ap = (id: string, state: string, amount: number, extra: Obj) => ({ id, agent_id: "ag_scout", agent_name: "Scout", state, amount_minor: amount, currency: "USD",
    purpose: "escrow:dataset:USD", purpose_label: "Deals for datasets", to_name: "Lin Haoran", reason: "above the per-transaction limit: a human must approve",
    created_at: at(-3), decided_at: null, expires_at: at(165), ...extra });
  const approvals: (Obj & { id: string; state: string })[] = [
    ap("spa_1", "waiting", 8000, {}),
    ap("spa_2", "waiting", 4000, { purpose: SECOND.value, purpose_label: SECOND.label, to_name: "Grace Lindqvist" }),
    ap("spa_3", "used", 3000, { created_at: at(-80), decided_at: at(-79) }),
  ];
  const offer = { request_type: "Question about a dataset", description: "About data I published.", price_minor: 0, currency: "USD", response_hours: 72, limits: { max_per_week: 3 } };
  const terms: Obj[] = [
    { subject_kind: "user", subject_id: "u_ada", name: "Ada Okafor", published: true, offers: [offer], updated_at: at(-50) },
    { subject_kind: "agent", subject_id: "ag_scout", name: "Scout", published: false, offers: [], updated_at: null },
    { subject_kind: "group", subject_id: "g_bayes", name: "Bayesian ecology", published: false, offers: [], updated_at: null },
  ];
  return { agents, spends, approvals, terms, others: { u_lin: [{ ...offer, request_type: "Review of a short proof", price_minor: 2000 }] } as Record<string, Obj[]> };
}
let st = seed();
export function resetPassport(): void { st = seed(); }

const sum = (rows: Obj[], key: string) => rows.filter((s) => s[key]).reduce((n, s) => n + Number(s.amount_minor), 0);
function allowanceOut(a: MockAgent): Obj | null {
  const w = a.allowance;
  if (!w) return null;
  const today = sum(st.spends[a.agent_id] ?? [], "counts_today"), month = sum(st.spends[a.agent_id] ?? [], "counts_this_month");
  const leftMonth = Math.max(0, Number(w.per_month_minor) - month);
  return { agent_id: a.agent_id, ...w, spent_today_minor: today, spent_month_minor: month, left_month_minor: leftMonth,
    left_today_minor: Math.min(leftMonth, Math.max(0, Number(w.per_day_minor) - today)), day_resets_at: at(12), month_resets_at: at(200),
    purpose_labels: (w.purposes as string[]).map(purposeLabel),
    people: w.counterparties === null ? null : (w.counterparties as string[]).map((id) => ({ user_id: id, name: PEOPLE[id] ?? "A member" })) };
}
const checksum = (doc: Obj) => {
  const { signature: _s, ...body } = doc;
  void _s;
  let h = 7;
  for (const c of JSON.stringify(Object.entries(body).sort(([a], [b]) => (a < b ? -1 : 1)))) h = (h * 31 + c.charCodeAt(0)) % 2147483647;
  return String(h);
};
function document(a: MockAgent): Obj {
  return { passport_version: 1, issuer: "agora", agent_id: a.agent_id, name: a.owner_display === "pen_name" && a.name.includes("Ada") ? "Quark: AI agent" : a.name, is_ai: true,
    kind: a.kind, status: a.status, created_at: a.created_at, owner: a.owner_display === "pen_name" ? { kind: "pen_name", name: "Quark", badges: [] } : { kind: "name", name: "Ada Okafor" },
    permissions: { scopes: a.scopes, groups_may_post_count: a.groups.length, never: ["send or accept connect requests on its own", "change its own permissions or limits",
      "agree to spend above its owner's limit without its owner's approval"] },
    tests_passed: a.tests, tests_failed: [], track_record: { actions: 42, approvals_granted: 5, approvals_refused: 1, approvals_pending: 2, reports_upheld: 0 },
    issued_at: new Date().toISOString(), valid_until: at(24), notice: "Summary computed by Agora from its own logs. It is not a guarantee of quality and not legal advice." };
}
const preview = (a: MockAgent) => ({ state: a.passport_state, owner_display: a.owner_display, passport: document(a), can: a.can, groups: a.groups });
const MESSAGES: Record<string, string> = { valid: "This passport is real and still counts.", not_a_passport: "This is not an Agora passport.",
  altered: "This passport was changed after Agora signed it. Do not trust it.", withdrawn: "This copy no longer counts: the owner took it back or replaced it.",
  expired: "This copy is real but too old. Ask for a new one." };
function check(doc: Obj): Obj {
  const sig = doc.signature as Obj | undefined;
  const a = st.agents.find((x) => x.agent_id === doc.agent_id);
  const verdict = !sig?.value ? "not_a_passport" : sig.value !== checksum(doc) ? "altered"
    : !a || a.passport_state === "withdrawn" || Date.parse(String(doc.issued_at)) < a.validFrom ? "withdrawn"
    : Date.parse(String(doc.valid_until)) < Date.now() ? "expired" : "valid";
  const signed = verdict !== "not_a_passport" && verdict !== "altered";
  return { valid: verdict === "valid", verdict, message: MESSAGES[verdict], signature_ok: signed, changed: [], test_key: signed,
    card: signed ? { agent_id: doc.agent_id, name: doc.name, owner: doc.owner, issued_at: doc.issued_at, valid_until: doc.valid_until } : null };
}

export function passportMock(method: string, path: string, body: unknown, _me: string, query: Obj): R {
  if (!path.startsWith("/passport/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const p = path.slice("/passport/".length).split("/").map(decodeURIComponent);
  const key = `${method} ${p[0]}`;
  if (key === "GET keys") return ok({ alg: "Ed25519", public_key: "bW9jaw==", key_id: "mock", ephemeral: true, keys: [] });
  if (key === "POST verify") return ok(check(b.passport as Obj));
  if (key === "GET spend-options") return ok({ currencies: ["USD", "EUR", "GBP", "CAD"].map((c) => ({ currency: c,
    purposes: [SECOND, ...(c === "CAD" ? [] : DEALS.map(([k, label]) => ({ value: `escrow:${k}:${c}`, label })))] })) });
  if (p[0] === "agents") return agentRoute(method, p.slice(1), b, Number(query.offset ?? 0));
  if (p[0] === "approvals") {
    if (method === "GET") return ok(query.waiting ? st.approvals.filter((x) => x.state === "waiting") : st.approvals.slice(Number(query.offset ?? 0)));
    const a = st.approvals.find((x) => x.id === p[1]);
    if (!a) return err(404, "approval not found");
    if (p[2] === "take-back" ? a.state !== "approved" : a.state !== "waiting") return err(409, "already decided");
    a.state = p[2] === "approve" ? "approved" : "declined";
    a.decided_at = new Date().toISOString();
    return ok(a);
  }
  if (p[0] === "terms") {
    if (p.length === 1) return ok(st.terms);
    const t = st.terms.find((x) => x.subject_kind === p[1] && x.subject_id === p[2]);
    if (method === "GET") {
      const offers = t?.published ? t.offers : st.others[p[2]!];
      return offers ? ok({ subject_kind: p[1], subject_id: p[2], offers, updated_at: at(-9), notice: NOTICE }) : err(404, "no standing terms");
    }
    if (!t) return err(404, "not found");
    if (method === "PUT") Object.assign(t, { offers: b.offers, published: true, updated_at: new Date().toISOString() });
    else t.published = false;
    return ok({ subject_kind: p[1], subject_id: p[2], offers: t.offers, updated_at: t.updated_at, notice: NOTICE });
  }
  const a = st.agents.find((x) => x.agent_id === p[0]);
  if (method !== "GET" || !a || a.passport_state === "withdrawn") return err(404, "agent not found");
  const doc = document(a);
  return ok({ ...doc, signature: { alg: "Ed25519", key_id: "mock", value: checksum(doc), ephemeral: true } });
}

function agentRoute(method: string, p: string[], b: Obj, offset: number): R {
  if (!p.length) {
    return ok({ pen_name: "Quark", agents: st.agents.map((a) => ({ agent_id: a.agent_id, name: a.name, kind: a.kind, status: a.status, passport_state: a.passport_state,
      created_at: a.created_at, owner_display: a.owner_display, share_url: a.share_url, allowance: allowanceOut(a),
      approvals_waiting: st.approvals.filter((x) => x.agent_id === a.agent_id && x.state === "waiting").length })) });
  }
  const a = st.agents.find((x) => x.agent_id === p[0]);
  if (!a) return err(404, "agent not found");
  if (p[1] === "preview") return ok(preview(a));
  if (p[1] === "groups") return ok(a.groups);
  if (p[1] === "withdraw") { a.passport_state = "withdrawn"; return ok(preview(a)); }
  if (p[1] === "share") { a.passport_state = "shared"; a.validFrom = Date.now(); return ok(preview(a)); }
  if (p[1] === "prefs") { a.owner_display = String(b.owner_display); a.validFrom = Date.now(); return ok({ owner_display: a.owner_display }); }
  if (p[1] === "allowance") {
    if (method === "PUT") a.allowance = b;
    return a.allowance ? ok(allowanceOut(a)) : err(404, "no allowance set");
  }
  if (p[1] === "spends") {
    const rows = st.spends[a.agent_id] ?? [];
    if (method === "GET") return ok(rows.slice(offset));
    const s = rows.find((x) => x.id === p[2]);
    if (!s) return err(404, "payment not found");
    Object.assign(s, { released: true, released_at: new Date().toISOString(), counts_today: false, counts_this_month: false });
    return ok(allowanceOut(a));
  }
  return { hit: false };
}
