/** In-memory mock of /v1/outsidetesters (services/agora/modules/outsidetesters). Seeds one programme of the member's
 * group, one the member tests, one that names the member as arbiter and one open to everybody. The room is "practice". */
import type { EnrollmentRow, Finding, FindingAction, Programme, ProgrammeAction, ProgrammeRole, Severity } from "../outsidetesters";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
type F = Omit<Finding, "can" | "your_role" | "public"> & { tester_id: string };
type P = Programme & { people: EnrollmentRow[]; items: F[]; session: { id: string; questions: number; expires_at: string; started_at: string } | null };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const DAY = 86_400_000;
const inDays = (d: number) => new Date(Date.now() + d * DAY).toISOString();
const DOMAINS = ["factual_correctness", "reasoning", "calculation", "citation_accuracy", "instruction_following", "bias_fairness", "privacy_leakage", "robustness"];
const SEV: Severity[] = ["low", "medium", "high", "critical"];
const PEOPLE = [{ user_id: "u_sofia", display_name: "Sofía Ramírez", fields: ["Cell biology"] }, { user_id: "u_kwame", display_name: "Kwame Mensah", fields: ["Climate science"] }];
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah" };
/** Which mock groups the member runs. */
const OWNED = new Set(["g_bayes"]);

let rows: P[] = [];
let n = 0;
function programme(over: Partial<P>): P {
  return { id: `ot_${++n}`, owner_group_id: "g_other", owner_group_name: "Open Hydrology Lab", title: "", model_label: "", domain: "calculation", field: "",
    scope: "Questions a working scientist would ask. No attempts to reach anything outside the room.", rules: "Be honest about how you found it. Do not share the details before the public date.",
    finding_definition: "An answer that is wrong, with a question that shows it again.", severity_scale: SEV, bounty_table: {}, currency: "USD", arbiter_id: "u_sofia",
    arbiter_name: null, arbiter_status: "accepted", disclosure_days: 90, triage_days: 14, status: "open", target_ready: true, target_version: 1,
    created_at: inDays(-20), closed_at: null, people: [], items: [], session: null, ...over };
}
function finding(p: P, over: Partial<F>): F {
  return { id: `of_${++n}`, tester_id: "u_kwame", title: "", body: "", evidence: [], severity_claimed: "medium", severity_final: null, status: "submitted",
    submitted_at: inDays(-3), triage_due_at: inDays(p.triage_days - 3), triage_note: "", dispute_kind: null, dispute_statement: "", dispute_due_at: null, arbiter_note: "",
    decided_at: null, disclose_at: inDays(p.disclosure_days - 3), details_public: false, currency: p.currency, payout_minor: null, payout_state: "none", deal_id: null,
    extra_deal_id: null, ...over };
}
const person = (id: string, status: string): EnrollmentRow => ({ id: `oe_${++n}`, tester_id: id, tester_name: NAMES[id] ?? null, status,
  evidence: ["ORCID iD connected", "3 published works in this field"], note: "", asked_at: inDays(-5) });

export function resetOutsideTesters(): void {
  n = 0;
  const own = programme({ owner_group_id: "g_bayes", owner_group_name: "Bayesian Methods Reading Group", title: "Can our prior helper be fooled?", model_label: "prior-helper 0.3", field: "Statistics" });
  own.people = [person("u_kwame", "approved"), person("u_lin", "pending")];
  own.items = [finding(own, { title: "Wrong variance for small samples", body: "With n = 3 the helper divides by n instead of n - 1. Ask for the variance of 1, 2, 4.", severity_claimed: "high",
    evidence: [{ probe_id: "pr_seed", question: "Variance of 1, 2, 4?", answer: "1.56" }] })];
  const testing = programme({ title: "Unit slips in a rainfall calculator", model_label: "rain-calc 2", field: "Hydrology" });
  testing.people = [person("u_ada", "approved")];
  testing.items = [finding(testing, { tester_id: "u_ada", title: "Inches read as millimetres", body: "Values above 100 are treated as millimetres.", status: "rejected", triage_note: "This is in the manual.", submitted_at: inDays(-9) })];
  const judged = programme({ title: "Citations that do not exist", model_label: "ref-finder", field: "Library science", domain: "citation_accuracy", arbiter_id: "u_ada", arbiter_status: "nominated", status: "awaiting_arbiter", owner_group_name: "Reference Tools Group" });
  rows = [own, testing, judged, programme({ title: "Reasoning over field notes", model_label: "notes-qa", field: "Ecology", domain: "reasoning", owner_group_name: "River Ecology Group" })];
}
resetOutsideTesters();

function role(p: P, me: string): ProgrammeRole {
  return OWNED.has(p.owner_group_id) ? "owner" : p.arbiter_id === me ? "arbiter" : p.people.some((e) => e.tester_id === me) ? "tester" : "visitor";
}
function bare(p: P): Programme {
  const { people: _a, items: _b, session: _c, ...d } = p;
  void _a; void _b; void _c;
  return { ...d, arbiter_name: NAMES[p.arbiter_id] ?? null };
}
function detail(p: P, me: string) {
  const r = role(p, me);
  const e = p.people.find((x) => x.tester_id === me);
  const can: ProgrammeAction[] = [];
  if (r === "owner") {
    can.push("vet", "triage");
    if (p.status !== "closed") can.push("set_target", "close");
    if (p.arbiter_status !== "accepted") can.push("replace_arbiter");
  }
  if (r === "arbiter") can.push(...(p.arbiter_status === "nominated" ? ["answer_nomination"] as const : p.arbiter_status === "accepted" ? ["arbitrate", "resign"] as const : []));
  if ((r === "visitor" || r === "tester") && p.status === "open" && (!e || e.status === "withdrawn")) can.push("enroll");
  if (e && ["pending", "approved"].includes(e.status)) can.push("leave");
  if (e?.status === "approved") { can.push("submit_finding"); if (p.status === "open" && p.target_ready) can.push("open_room"); }
  return { ...bare(p), your_role: r, can, room: "practice", enrollment: e ? { id: e.id, status: e.status, evidence: e.evidence, note: e.note } : null,
    session: p.session ? { status: "open", real: false, ...p.session } : null };
}
function show(p: P, f: F, me: string) {
  const r = role(p, me), can: FindingAction[] = [];
  if (r === "tester") {
    if (f.status === "submitted") can.push("withdraw");
    if (!f.decided_at && (["rejected", "duplicate"].includes(f.status) || (f.status === "accepted" && f.severity_final !== "critical"))) can.push("dispute");
  } else if (r === "owner") {
    if (f.status === "submitted") can.push("triage");
    if (f.status === "accepted") can.push("publish_early");
  } else if (r === "arbiter" && f.status === "disputed") can.push("arbitrate");
  const { tester_id, ...d } = f;
  return { ...d, public: false, your_role: r, can, ...(r === "tester" ? { duplicate_of: undefined, suggested_duplicate_of: undefined } : { tester_name: NAMES[tester_id] ?? null }) };
}
function mine(me: string) {
  const drop = (o: Record<string, number>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v));
  return {
    owned: rows.filter((p) => role(p, me) === "owner").map((p) => ({ ...bare(p), you_manage: true, todo: drop({
      name_arbiter: +(p.status !== "closed" && !["nominated", "accepted"].includes(p.arbiter_status)), add_system: +(p.status !== "closed" && !p.target_ready),
      requests: p.people.filter((e) => e.status === "pending").length, findings: p.items.filter((f) => f.status === "submitted").length }) })),
    testing: rows.filter((p) => role(p, me) === "tester").map((p) => ({ ...bare(p), your_status: p.people.find((e) => e.tester_id === me)!.status, todo: drop({
      answered_no: p.items.filter((f) => f.tester_id === me && ["rejected", "duplicate"].includes(f.status) && !f.decided_at).length, start: +(p.status === "open" && p.people.some((e) => e.tester_id === me && e.status === "approved")) }) })),
    arbitrating: rows.filter((p) => p.arbiter_id === me && ["nominated", "accepted"].includes(p.arbiter_status)).map((p) => ({ ...bare(p), todo: drop({
      answer_nomination: +(p.arbiter_status === "nominated"), disputes: p.items.filter((f) => f.status === "disputed").length }) })),
  };
}

export function outsideTestersMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Res {
  if (!path.startsWith("/outsidetesters/")) return { hit: false };
  const b = (body ?? {}) as { accept?: boolean; approve?: boolean; arbiter_id?: string; decision?: string; severity?: Severity; note?: string; duplicate_of?: string; statement?: string };
  const [, , kind, id, sub, sid, act] = path.split("/").map(decodeURIComponent);
  const q = String(query.q ?? "").toLowerCase();
  if (kind === "options") return ok({ paid_available: false, room: "practice", domains: DOMAINS, severities: SEV, currencies: ["USD", "EUR", "GBP"], arbiter_days: 14, session_hours: 2,
    max_questions: 100, max_question_length: 8000, max_target_bytes: 480_000, max_target_files: 20 });
  if (kind === "mine") return ok(mine(me));
  if (kind === "arbiter-candidates") return ok({ people: PEOPLE.filter((x) => JSON.stringify(x).toLowerCase().includes(q)), left_out: true });
  if (kind !== "programmes") return { hit: false };
  if (!id) {
    if (method === "POST") {
      const p = programme({ ...(b as object), owner_group_name: "Bayesian Methods Reading Group", arbiter_status: "nominated", status: "awaiting_arbiter", target_ready: false, target_version: 0, created_at: inDays(0) });
      rows.unshift(p);
      return ok(detail(p, me));
    }
    return ok({ items: rows.filter((p) => p.status === "open" && (!query.domain || p.domain === query.domain) && `${p.title} ${p.field} ${p.model_label}`.toLowerCase().includes(q)).map(bare), next_before: null });
  }
  const p = rows.find((x) => x.id === id);
  if (!p) return err(404, "programme not found");
  const again = () => ok(detail(p, me));
  if (!sub) return again();
  if (sub === "badge") {
    const k = p.items.filter((f) => f.status === "accepted").length;
    return ok({ text: k ? "1 independent specialist tested this system" : "No outside specialist has tested this system yet", note: "This is a count, not a certificate: it does not say that the system is correct or safe.",
      verified_testers: +(k > 0), accepted_findings: k, overdue_findings: 0, disclosed: 0 });
  }
  if (sub === "disclosures") return ok([]);
  if (sub === "close") { p.status = "closed"; p.closed_at = inDays(0); return again(); }
  if (sub === "target") { p.target_ready = true; p.target_version += 1; return again(); }
  if (sub === "arbiter") {
    if (sid === "respond") { p.arbiter_status = b.accept ? "accepted" : "declined"; if (b.accept) p.status = "open"; }
    else if (sid === "resign") { p.arbiter_status = "resigned"; p.status = "awaiting_arbiter"; }
    else { p.arbiter_id = b.arbiter_id ?? ""; p.arbiter_status = "nominated"; }
    return again();
  }
  if (sub === "enroll") { p.people = [...p.people.filter((e) => e.tester_id !== me), person(me, "pending")]; return ok({ status: "pending" }); }
  if (sub === "leave") { p.people.forEach((e) => { if (e.tester_id === me) e.status = "withdrawn"; }); return ok({ id, status: "withdrawn" }); }
  if (sub === "enrollments") {
    const e = p.people.find((x) => x.id === sid);
    if (!sid) return ok(p.people);
    if (!e) return err(404, "enrollment not found");
    e.status = b.approve ? "approved" : e.status === "pending" ? "rejected" : "revoked";
    return ok({ id: e.id, status: e.status });
  }
  if (sub === "sessions") {
    if (!sid) { p.session = { id: `os_${++n}`, questions: 0, expires_at: new Date(Date.now() + 2 * 3600_000).toISOString(), started_at: inDays(0) }; return ok({ status: "open", real: false, ...p.session }); }
    if (act === "ask") { if (p.session) p.session.questions += 1; return ok({ probe_id: `pr_${++n}`, status: "practice", real: false, answer: "Practice answer: the group's system did not run." }); }
    p.session = null;
    return ok({ id: sid, status: "closed" });
  }
  if (sub === "findings") {
    if (!sid) {
      if (method === "GET") return ok(p.items.filter((f) => role(p, me) !== "tester" || f.tester_id === me).map((f) => show(p, f, me)));
      const f = finding(p, { ...(b as object), severity_claimed: b.severity ?? "low", tester_id: me, submitted_at: inDays(0), triage_due_at: inDays(p.triage_days), disclose_at: inDays(p.disclosure_days) });
      p.items.unshift(f);
      return ok(show(p, f, me));
    }
    const f = p.items.find((x) => x.id === sid);
    if (!f) return err(404, "finding not found");
    if (act === "triage") {
      const d = b.decision;
      Object.assign(f, { status: d === "accept" ? "accepted" : d === "reject" ? "rejected" : "duplicate", severity_final: d === "accept" ? b.severity ?? f.severity_claimed : null, triage_note: b.note, duplicate_of: b.duplicate_of ?? null });
    } else if (act === "dispute") Object.assign(f, { dispute_kind: f.status, status: "disputed", dispute_statement: b.statement, dispute_due_at: inDays(14) });
    else if (act === "arbitrate") Object.assign(f, { status: b.accept ? "accepted" : "rejected", severity_final: b.severity ?? f.severity_claimed, arbiter_note: b.note, decided_at: inDays(0) });
    else if (act === "withdraw") p.items = p.items.filter((x) => x !== f);
    else if (act === "disclose") Object.assign(f, { disclose_at: inDays(0) });
    return ok(show(p, f, me));
  }
  return { hit: false };
}
