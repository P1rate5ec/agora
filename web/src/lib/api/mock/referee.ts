/** Mock of the Forgetful Referee (services/agora/modules/referee). Small in-memory state; resets with resetMock(). */
import type { RefereeAnswer, RefereeEvent, RefereeInfo, RefereeSession } from "../referee";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const fail = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const day = (n: number) => new Date(Date.UTC(2026, 11, 20 + n, 9)).toISOString();

const INFO: RefereeInfo = {
  available: true, where: "demo", overlap_only: false, max_secret_chars: 20000, max_questions: 5, max_question_chars: 300, cooldown_days: 30,
  text: "This is a test server: a stand-in answers instead of a real referee. Do not use real secrets.",
};

function base(id: string, over: Partial<RefereeSession>): RefereeSession {
  return {
    session_id: id, status: "proposed", purpose: "", version: 1, party_a: { kind: "user", id: "u_ada", name: "Ada Okafor" },
    party_b: { kind: "user", id: "u_lin", name: "Lin Haoran" }, questions: [{ id: "q1", text: "Do both texts describe the same method?" }],
    approved_by_sides: ["a"], secrets_submitted: [], answers: null, output_valid: null, runner: null, ran_at: null, erased_at: null,
    erasure_seal_id: null, created_at: day(0), expires_at: day(14), your_side: "a", can_act: true, waiting_for: ["b"], your_turn: false,
    can_edit_questions: true, can_cancel: true, ...over,
  };
}

function seed(): RefereeSession[] {
  const flip: Partial<RefereeSession> = { party_a: { kind: "user", id: "u_lin", name: "Lin Haoran" }, party_b: { kind: "user", id: "u_ada", name: "Ada Okafor" }, your_side: "b" };
  return [
    base("ref_ask", { ...flip, purpose: "Before we talk about working together", waiting_for: ["b"], your_turn: true,
      questions: [{ id: "q1", text: "Do both texts describe the same method?" }, { id: "q2", text: "Do both texts name the same funder?" }] }),
    base("ref_texts", { ...flip, status: "approved", approved_by_sides: ["a", "b"], secrets_submitted: ["a"], waiting_for: ["b"], your_turn: true, can_edit_questions: false }),
    base("ref_done", { status: "done", purpose: "Overlap of two grant plans", approved_by_sides: ["a", "b"], answers: { q1: "yes", q2: "cannot_say" }, output_valid: true,
      questions: [{ id: "q1", text: "Do both plans study the same question?" }, { id: "q2", text: "Would the two plans compete for the same call?" }],
      ran_at: day(1), erased_at: day(1), expires_at: null, waiting_for: [], can_edit_questions: false, can_cancel: false }),
  ];
}

let rows = seed();
let events: Record<string, RefereeEvent[]> = {};
let n = 0;
export function resetReferee(): void { rows = seed(); events = {}; n = 0; }

const OPEN = /^(what|which|who|where|when|why|how|list|tell|describe)\b/i;
function screen(questions: string[]) {
  const problems: Record<string, string[]> = {};
  questions.forEach((q, i) => {
    if (OPEN.test(q)) problems[i] = ["open question word"];
    else if (/password|secret key/i.test(q)) problems[i] = ["credential probing"];
  });
  return { ok: !Object.keys(problems).length, questions: questions.map((text, i) => ({ id: `q${i + 1}`, text })), problems, notes: {} };
}

/** Whose turn it is, worked out again after every change. */
function turn(s: RefereeSession): RefereeSession {
  const has = s.status === "proposed" ? s.approved_by_sides : s.status === "approved" ? s.secrets_submitted : (["a", "b"] as const);
  s.waiting_for = (["a", "b"] as const).filter((x) => !has.includes(x));
  s.your_turn = !!s.your_side && s.waiting_for.includes(s.your_side);
  const open = s.status === "proposed" || s.status === "approved";
  s.can_cancel = open;
  s.can_edit_questions = open && !s.secrets_submitted.length;
  if (!open) { s.expires_at = null; delete s.my_secret; }
  return s;
}
const log = (id: string, action: string, by: RefereeEvent["by"] = "you") => { (events[id] ??= []).push({ by, action, at: new Date().toISOString() }); };

export function refereeMock(method: string, path: string, body: unknown, me: string): Res {
  if (!path.startsWith("/referee/")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  if (path === "/referee/info") return ok(INFO);
  if (path === "/referee/screen") return ok(screen(b.questions as string[]));
  if (path === "/referee/sessions" && method === "GET") return ok(rows);
  if (path === "/referee/sessions" && method === "POST") {
    const other = b.party_b as { kind: "user" | "group"; id: string };
    const mine = b.party_a as { kind: "user" | "group"; id: string };
    const s = turn(base(`ref_new${++n}`, {
      party_a: { ...mine, name: mine.kind === "user" ? "Ada Okafor" : "Your group" }, purpose: String(b.purpose ?? ""), created_at: new Date().toISOString(),
      party_b: { ...other, name: other.id === "u_lin" ? "Lin Haoran" : other.kind === "group" ? "Reef Ecology Journal Club" : "Somebody" },
      questions: screen(b.questions as string[]).questions,
    }));
    if (mine.kind === "user" && mine.id !== me) return fail(403, "only the user or a group admin can act for a party");
    rows.unshift(s);
    log(s.session_id, "proposed");
    return ok(s);
  }
  const m = /^\/referee\/sessions\/([^/]+)(\/[a-z]+)?$/.exec(path);
  const s = m && rows.find((x) => x.session_id === decodeURIComponent(m[1]!));
  if (!m || !s || !s.your_side) return fail(404, "session not found");
  const step = m[2] ?? "";
  if (method === "GET") return ok(step === "/audit" ? events[s.session_id] ?? [{ by: s.your_side === "a" ? "you" : "other_side", action: "proposed", at: s.created_at }] : s);
  if (step === "/cancel" && s.can_cancel) {
    s.status = "cancelled"; s.erased_at = new Date().toISOString(); log(s.session_id, "cancelled");
  } else if (step === "/questions" && s.can_edit_questions) {
    s.questions = screen(b.questions as string[]).questions; s.version += 1; s.status = "proposed"; s.approved_by_sides = [s.your_side]; log(s.session_id, "edited");
  } else if (step === "/approve" && s.status === "proposed") {
    if (b.version !== s.version) return fail(409, "the questions changed; read them again");
    s.approved_by_sides = [...new Set([...s.approved_by_sides, s.your_side])].sort();
    if (s.approved_by_sides.length === 2) s.status = "approved";
    log(s.session_id, "approved");
  } else if (step === "/secret" && s.status === "approved") {
    s.secrets_submitted = [...new Set([...s.secrets_submitted, s.your_side])].sort();
    log(s.session_id, "secret_submitted");
    s.my_secret = { sha256: "3b".repeat(32), seal_id: null };
    if (s.secrets_submitted.length === 2) {
      const now = new Date().toISOString();
      Object.assign(s, { status: "done", ran_at: now, erased_at: now, output_valid: true, answers: Object.fromEntries(s.questions.map((q, i) => [q.id, (["yes", "no"] as RefereeAnswer[])[i % 2]])) });
      log(s.session_id, "ran", "referee");
      log(s.session_id, "erased", "referee");
    }
  } else return fail(409, "that is not possible now");
  return ok(turn(s));
}
