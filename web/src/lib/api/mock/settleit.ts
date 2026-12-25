/** In-memory mock of the Settle It routes. The other person "answers" right after each of your steps, so one person can
 * walk the whole flow; the seeded rows show the other states (an invitation for you, a test you run, a result). */
import type { ClaimIn, Dispute, SettlePage, SettleStatus, Slot } from "../settleit";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const NOTE = "No winner is declared beyond the pre-agreed criteria. Not legal advice and not arbitration; there is no betting and no scoreboard.";
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah", u_grace: "Grace Lindqvist" };
/** People the signed-in member knows. */
const CIRCLE = [{ user_id: "u_grace", display_name: "Grace Lindqvist", why: "Your connection" }, { user_id: "u_kwame", display_name: "Kwame Mensah", why: "In Reading club with you" }];
const DAY = 86_400_000;

interface Row {
  id: string; topic: string; status: SettleStatus; a: string; b: string;
  claims: Record<Slot, ClaimIn>; version: number; protocol: string; outcomes: Record<string, string>; proposedBy: Slot; signed: Slot[];
  runner: string | null; /** Who said they know the runner. */ known: Slot[]; approved: Slot[]; fee: { amount_minor: number; currency: string } | null; cancelBy: Slot | null;
  result: SettlePage["result"]; responses: SettlePage["responses"]; consent: string[];
}
const blank = (): ClaimIn => ({ claim: "", would_change_mind: "", prediction: "" });
const claim = (c: string): ClaimIn => ({ claim: c, prediction: "A gap of at least 10%", would_change_mind: "No gap across three runs" });
function row(id: string, topic: string, status: SettleStatus, a: string, b: string, extra: Partial<Row> = {}): Row {
  return { id, topic, status, a, b, claims: { A: blank(), B: blank() }, version: 0, protocol: "", outcomes: {}, proposedBy: "A", signed: [], runner: null, known: [],
    approved: [], fee: null, cancelBy: null, result: null, responses: [], consent: [], ...extra };
}
const TEST = { version: 1, protocol: "Run the assay three times at 37 C, blind to which batch is which, and compare the means.",
  outcomes: { supports_a: "Batch A is higher by 10% or more", supports_b: "Batch B is higher by 10% or more", inconclusive: "The difference is under 10%" } };
function seed(): Row[] {
  const both = { A: claim("Temperature drives the yield"), B: claim("The catalyst batch drives the yield") };
  return [
    row("si_invite", "Do late bloomers lose more seed in warm springs?", "invited", "u_lin", "u_ada"),
    row("si_run", "Is the zero-inflated model needed for these counts?", "running", "u_lin", "u_sofia", { ...TEST, claims: both, signed: ["A", "B"], runner: "u_ada", approved: ["A", "B"] }),
    row("si_done", "Does the IMEX scheme stay stable at large time steps?", "resulted", "u_lin", "u_ada", { ...TEST, claims: both, signed: ["A", "B"], runner: "u_lin", approved: ["A", "B"],
      result: { outcome: "supports_a", outcome_means: TEST.outcomes.supports_a, observations: "Three runs, all above the threshold.", evidence_url: "https://example.org/runs",
        data_sha256: null, standing: "waiting", answers: { A: { verdict: "acknowledged", reason: "" } }, answer_by: new Date(Date.now() + 14 * DAY).toISOString() } }),
    row("si_ask", "Do quieter labs report fewer errors?", "sealed", "u_lin", "u_ada", { ...TEST, claims: both, signed: ["A", "B"], runner: "u_kwame", approved: ["A"], known: ["A"] }),
  ];
}
let rows = seed();
let next = 1;
export function resetSettleit(): void { rows = seed(); next = 1; }

const slotOf = (r: Row, me: string): Slot | "runner" => (r.a === me ? "A" : r.b === me ? "B" : "runner");
const full = (c: ClaimIn) => !!(c.claim && c.prediction && c.would_change_mind);
const flip = (s: Slot): Slot => (s === "A" ? "B" : "A");

const fingerprint = (r: Row) => JSON.stringify([r.version, r.claims]);

function steps(r: Row, me: string): Pick<Dispute, "actions" | "waiting_on" | "turn"> {
  const you = slotOf(r, me);
  const acts: string[] = [];
  let waiting: (Slot | "runner")[] = [];
  const party = you !== "runner";
  const runnerSlot = r.runner === r.a ? "A" : r.runner === r.b ? "B" : null;
  if (r.status === "invited") { waiting = ["B"]; if (you === "B") acts.push("decline", "accept"); }
  else if (r.status === "negotiating") {
    const missing = (["A", "B"] as Slot[]).filter((s) => !full(r.claims[s]));
    waiting = missing.length ? missing : !r.version ? ["A", "B"] : (["A", "B"] as Slot[]).filter((s) => !r.signed.includes(s));
    if (party) { acts.push("write_claim"); if (!missing.length) { acts.push("propose_test"); if (r.version) acts.push(r.signed.includes(you as Slot) ? "unsign" : "sign"); } }
  } else if (r.status === "sealed") {
    waiting = r.runner ? (["A", "B"] as Slot[]).filter((s) => !r.approved.includes(s)) : ["A", "B"];
    if (party) { if (!r.runner) acts.push("choose_runner"); else { if (!r.approved.includes(you as Slot)) acts.push("approve_runner"); acts.push("reject_runner"); } }
  } else if (r.status === "lab_pending") {
    waiting = ["runner"];
    if (party) acts.push("reject_runner"); else acts.push("decline_run", "accept_run");
  } else if (r.status === "running") {
    waiting = [runnerSlot ?? "runner"];
    if (r.runner === me) { acts.push("submit_result"); if (!party) acts.push("step_down"); }
    if (party) {
      if (r.cancelBy && r.cancelBy !== you) { acts.push("agree_stop", "keep_running"); waiting = [you]; }
      else acts.push(r.cancelBy ? "keep_running" : "request_stop");
    }
  } else if (r.status === "resulted" && r.result) {
    waiting = r.result.standing === "waiting" ? (["A", "B"] as Slot[]).filter((s) => !r.result!.answers[s]) : [];
    if (party) {
      const mine = r.result.answers[you as Slot]?.verdict;
      if (mine !== "acknowledged") acts.push("acknowledge");
      if (mine !== "contested") acts.push("contest");
      if (!r.responses.some((x) => x.party === you)) acts.push("respond");
    }
  }
  if ((party && ["negotiating", "sealed", "lab_pending"].includes(r.status)) || (r.status === "invited" && you === "A")) acts.push("withdraw");
  const turn = waiting.includes(you) ? (waiting.length === 2 && (r.status === "sealed" ? !r.runner : r.status === "negotiating" && full(r.claims.A) && full(r.claims.B)) ? "either" : "you")
    : waiting.length ? (waiting[0] === "runner" ? "runner" : "other") : "none";
  return { actions: acts, waiting_on: waiting, turn };
}

function view(r: Row, me: string, withPage = false): Dispute {
  const you = slotOf(r, me);
  const shown = ["sealed", "lab_pending", "running", "resulted"].includes(r.status) || (full(r.claims.A) && full(r.claims.B));
  const name = (id: string) => NAMES[id] ?? "Member";
  const d: Dispute = {
    id: r.id, topic: r.topic, status: r.status, party_a_id: r.a, party_b_id: r.b, current_version: r.version,
    sealed_version: ["sealed", "lab_pending", "running", "resulted"].includes(r.status) ? r.version : null,
    lab_user_id: r.runner, escrow_deal_id: null, escrow_note: "", publish_consent: r.consent, you,
    names: { A: name(r.a), B: name(r.b), runner: r.runner ? name(r.runner) : null },
    runner_is: r.runner ? (r.runner === r.a ? "A" : r.runner === r.b ? "B" : "third") : null,
    runner_known_to: r.known, you_know_runner: r.status === "sealed" && you !== "runner" && r.known.length > 0 && !r.known.includes(you) && CIRCLE.some((c) => c.user_id === r.runner),
    fee: r.fee, deadline_at: new Date(Date.now() + 14 * DAY).toISOString(), overdue: false, cancel_requested_by: r.cancelBy, ...steps(r, me),
  };
  if (!withPage) return d;
  const one = (s: Slot) => {
    const visible = shown || you === s;
    const c = visible ? r.claims[s] : blank();
    return { name: name(s === "A" ? r.a : r.b), ...c, submitted: full(r.claims[s]), hidden: !visible, revised: false };
  };
  const test = r.version ? { version: r.version, protocol: r.protocol, outcomes: r.outcomes } : null;
  d.page = {
    id: r.id, topic: r.topic, status: r.status, claims_and_predictions: { A: one("A"), B: one("B") },
    agreed_test: test && d.sealed_version ? { ...test, sealed_sha256: "3f9a".repeat(16), seal_id: null } : null,
    proposed_test: test && !d.sealed_version ? { ...test, proposed_by: r.proposedBy, signed_by: r.signed, agreement: shown ? fingerprint(r) : null } : null,
    result: r.result, responses: r.responses, paid_available: false, publish_available: false, note: NOTE,
  };
  return d;
}

export function settleitMock(method: string, path: string, body: unknown, me: string): Res {
  if (!path.startsWith("/settleit/")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  if (path === "/settleit/disputes") {
    if (method === "GET") return ok(rows.filter((r) => [r.a, r.b].includes(me) || (r.runner === me && ["lab_pending", "running", "resulted"].includes(r.status))).map((r) => view(r, me)));
    const r = row(`si_new${next++}`, String(b.topic), "invited", me, String(b.other_user_id));
    rows.unshift(r);
    return ok(view(r, me));
  }
  if (path.startsWith("/settleit/moderation/")) return { hit: false }; // the staff queue mock answers
  if (path.startsWith("/settleit/reports/")) return ok({ status: "reported" });
  const m = /^\/settleit\/(disputes|public)\/([^/]+)(?:\/(.+))?$/.exec(path);
  const r = m && rows.find((x) => x.id === m[2]);
  if (!m || !r) return err(404, "dispute not found");
  if (m[1] === "public") {
    // Publishing is off by default, on the server as well. The finished record can be opened to see the reader's page.
    if (r.status !== "resulted") return err(404, "not found");
    const p = view(r, r.a, true).page!;
    const c = p.claims_and_predictions;
    return ok({ ...p, claims_and_predictions: { A: { ...c.A, name: "Party A" }, B: { ...c.B, name: "Party B" } } });
  }
  const act = m[3] ?? "";
  const you = slotOf(r, me);
  const them: Slot = you === "B" ? "A" : "B";
  if (method === "GET" && !act) {
    // the other person has had time to act since you last looked
    if (r.status === "invited" && you === "A") r.status = "negotiating";
    return ok(view(r, me, true));
  }
  const can = (a: string) => steps(r, me).actions.includes(a);
  const refuse = () => err(409, "this step is not open right now");
  if (act === "respond") { if (!can(b.accept ? "accept" : "decline")) return refuse(); r.status = b.accept ? "negotiating" : "declined"; }
  else if (act === "withdraw") {
    if (r.status === "running") { if (r.cancelBy && r.cancelBy !== you) r.status = "withdrawn"; else r.cancelBy = you as Slot; }
    else if (can("withdraw")) r.status = "withdrawn"; else return refuse();
  } else if (act === "keep-running") r.cancelBy = null;
  else if (act === "claim") {
    if (!can("write_claim")) return refuse();
    r.claims[you as Slot] = { claim: String(b.claim), prediction: String(b.prediction), would_change_mind: String(b.would_change_mind) };
    r.signed = [];
    if (!full(r.claims[them])) r.claims[them] = claim("I expect the opposite");
  } else if (act === "tests") {
    if (!can("propose_test")) return refuse();
    const c = b.success_criteria as Record<string, string>;
    Object.assign(r, { version: r.version + 1, protocol: String(b.protocol), outcomes: { ...c, inconclusive: String(b.inconclusive_criteria) }, proposedBy: you, signed: [] });
  } else if (act === "sign") {
    if (method === "DELETE") { if (!can("unsign")) return refuse(); r.signed = r.signed.filter((s) => s !== you); }
    else {
      if (!can("sign")) return refuse();
      if (b.agreement && b.agreement !== fingerprint(r)) return err(409, "a claim changed after you opened this; read it again before you sign");
      r.signed = [you as Slot, them];  // they sign the same version
      r.status = "sealed";
    }
  } else if (act === "lab-candidates") return ok([{ user_id: "u_kwame", display_name: "Kwame Mensah", why: "Works on climate data and extremes" }]);
  else if (act === "lab-circle") return ok(CIRCLE.filter((c) => ![r.a, r.b].includes(c.user_id)));
  else if (act === "lab") {
    if (r.status !== "sealed") return refuse();
    r.runner = String(b.lab_user_id);
    r.known = b.from_circle ? [you as Slot] : [];
    r.approved = [you as Slot, them];
    r.status = r.runner === r.a || r.runner === r.b ? "running" : "lab_pending";
    if (r.status === "lab_pending") r.status = "running";
  } else if (act === "lab/approve") {
    if (view(r, me).you_know_runner) {
      if (!b.know_them) return err(409, "you know this person too: agree again and say so, and the other side will see it");
      r.known = ["A", "B"];
    }
    r.approved = ["A", "B"]; r.status = r.runner === r.a || r.runner === r.b ? "running" : "lab_pending"; }
  else if (act === "lab/reject" || act === "lab/step-down" || (act === "lab/answer" && !b.accept)) { r.runner = null; r.known = []; r.approved = []; r.status = "sealed"; }
  else if (act === "lab/answer") r.status = "running";
  else if (act === "result") {
    if (!can("submit_result")) return refuse();
    const mine = you === "runner" ? {} : { [you]: { verdict: "acknowledged" as const, reason: "" } };
    r.result = { outcome: String(b.outcome), outcome_means: r.outcomes[String(b.outcome)] ?? null, observations: String(b.observations ?? ""),
      evidence_url: String(b.evidence_url ?? ""), data_sha256: (b.data_sha256 as string) || null, standing: "waiting", answers: mine,
      answer_by: new Date(Date.now() + 14 * DAY).toISOString() };
    r.status = "resulted";
  } else if (act === "result/answer") {
    if (!r.result || you === "runner") return refuse();
    const answers = { ...r.result.answers, [you]: { verdict: b.verdict as "acknowledged" | "contested", reason: String(b.reason ?? "") } };
    if (!answers[flip(you)]) answers[flip(you)] = { verdict: "acknowledged", reason: "" };
    const verdicts = Object.values(answers).map((a) => a!.verdict);
    r.result = { ...r.result, answers, standing: verdicts.includes("contested") ? "contested" : "acknowledged" };
  } else if (act === "responses") { if (!can("respond")) return refuse(); r.responses = [...r.responses, { party: you as Slot, text: String(b.text) }]; }
  else if (act === "publish") r.consent = b.publish ? [me] : [];
  else return { hit: false };
  return ok(view(r, me));
}
