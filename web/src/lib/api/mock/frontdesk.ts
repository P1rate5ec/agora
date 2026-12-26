/** Mock of services/agora/modules/frontdesk: enough of the server's rules to try every screen. Two desks of the
 * member's own (one with an AI, one waiting for proof of authorship) and one they are invited to help with.
 * Tests: setMockFrontdesk({ aiReady: false }) turns AI off as on a server without a model. */
import { MOCK_DESK, type AskedItem, type AskResult, type Desk, type DeskQuestion, type Note, type PublicDesk } from "../frontdesk";

type Body = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const H = 3600_000;
const ago = (h: number) => new Date(Date.now() - h * H).toISOString();
const LABEL: Record<string, string> = { desk: "AI answer from the desk. It may be wrong.", approved: "Written by AI and checked by the author.", assisted: "Written with AI help, approved by the author.", author: "Answered by the author" };

let desks: Desk[] = [];
let notes: Record<string, Note[]> = {};
let qs: Record<string, DeskQuestion[]> = {};
let asked: AskedItem[] = [];
let aiReady = true;
let n = 0;

const q = (id: string, text: string, x: Partial<DeskQuestion> = {}): DeskQuestion => ({
  id, text, status: "escalated", answer: "", answered_by: "", draft_answer: "", escalation_reason: "author_answers", sources: [],
  ask_count: 1, published: false, asker_is_member: true, asker_ignored: false, ai_ok: true, created_at: ago(3), answered_at: null, ...x });

export function resetFrontdesk(): void {
  n = 0;
  aiReady = true;
  const base = { ...MOCK_DESK, desk_owner: { display_name: "You", verified: true }, allow_anonymous: true, away: false, away_message: "", ai_ready: true, owner_id: "me", accepting_questions: true };
  desks = [
    { ...base, id: "desk_1", status: "active", role: "owner", ai_answers: true, ai_answers_wanted: true, approve_first: 5, approved_count: 2, digest: "instant",
      staff: [{ user_id: "u_lin", display_name: "Lin Haoran", accepted: true }, { user_id: "u_kwame", display_name: "Kwame Mensah", accepted: false }] },
    { ...base, id: "desk_2", slug: "drought-recovery-2025", title: "Drought recovery of soil microbes in three grasslands", year: 2025, doi: "10.1234/drought.2025",
      desk_owner: { display_name: "You", verified: false }, status: "pending_verification", accepting_questions: false, role: "owner", ai_answers: false,
      ai_answers_wanted: false, approve_first: 5, approved_count: 0, digest: "instant", staff: [] },
    { ...base, id: "desk_3", slug: "bloom-timing-2024", title: "Bloom timing from satellites", authors: ["Mira Castell"], year: 2024, doi: "10.1234/bloom.2024",
      desk_owner: { display_name: "Mira Castell", verified: true }, status: "active", role: "invited", owner_id: "u_mira" },
  ];
  notes = { desk_1: [
    { id: "n1", title: "15N labelling", body: "We used 15N-ammonium sulphate at 98 atom percent, 5 mg per pot, watered in over two days.", kind: "protocol", quotable: true, source_question_id: null, updated_at: ago(48) },
    { id: "n2", title: "Plot 7 was flooded", body: "Plot 7 flooded in week 3 and was left out of figure 2. The reviewers know.", kind: "pitfall", quotable: false, source_question_id: null, updated_at: ago(30) },
  ] };
  qs = { desk_1: [
    q("q_a", "Which form of 15N did you use, and how much per pot?", { created_at: ago(26), escalation_reason: "needs_approval",
      draft_answer: "15N-ammonium sulphate at 98 atom percent, 5 mg per pot, watered in over two days. [N1]", sources: [{ ref: "N1", title: "15N labelling", quotable: true }] }),
    q("q_b", "Did shading change the fungal community itself, or only the nitrogen flow?", { created_at: ago(5), escalation_reason: "no_notes", ask_count: 3 }),
    q("q_c", "Can I reuse your photographs of the root windows in a lecture?", { created_at: ago(1), asker_is_member: false, ai_ok: false }),
    q("q_d", "Was nitrogen labelled with 15N?", { status: "resolved", answered_by: "author", answer: "Yes, 15N-ammonium in all plots.", published: true, created_at: ago(90), answered_at: ago(80), ask_count: 6 }),
    q("q_e", "How long did the pots stay under shade?", { status: "answered", answered_by: "desk", answer: "Six weeks, according to the abstract. [A]", sources: [{ ref: "A", title: "Paper abstract", quotable: true }], created_at: ago(70), answered_at: ago(70) }),
  ] };
  asked = [
    { slug: "bloom-timing-2024", title: "Bloom timing from satellites", question_id: "a1", question: "How many overlap years did you use?", status: "resolved", answered: true, answer: "Two. Three would be safer.", answered_by: "author", label: LABEL.author!, message: "", asked_at: ago(50), citations: [] },
    { slug: "bloom-timing-2024", title: "Bloom timing from satellites", question_id: "a2", question: "Is the processing code public?", status: "escalated", answered: false, answer: "", answered_by: "", label: "", message: "Your question is with the author. Their answer will show here.", asked_at: ago(4), citations: [] },
  ];
}
resetFrontdesk();
export function setMockFrontdesk(o: { aiReady?: boolean }): void {
  if (o.aiReady !== undefined) aiReady = o.aiReady;
}

const view = (d: Desk): Desk => ({ ...d, ai_ready: aiReady, ai_answers: Boolean(d.ai_answers_wanted) && aiReady,
  waiting: d.role === "invited" ? undefined : (qs[d.id] ?? []).filter((x) => x.status === "escalated").length });

function onQuestion(d: Desk, x: DeskQuestion, action: string, b: Body, query: Body): Res {
  const done = x.status === "answered" || x.status === "resolved";
  const saveNote = (quotable: boolean): Note => {
    const note: Note = { id: `n_new${++n}`, title: String(b.note_title || x.text.slice(0, 80)), body: `Q: ${x.text}\nA: ${x.answer}`, kind: "faq", quotable, source_question_id: x.id, updated_at: ago(0) };
    notes[d.id] = [note, ...(notes[d.id] ?? []).filter((z) => z.source_question_id !== x.id)];
    return note;
  };
  switch (action) {
    case "answer":
      if (done && !b.replace) return err(409, "this question was already answered");
      Object.assign(x, { status: "resolved", answered_by: b.from_draft ? "assisted" : "author", answer: b.text, draft_answer: "", sources: [], answered_at: ago(0), published: Boolean(b.publish) || (done && x.published) });
      if (b.save_as_note) saveNote(Boolean(b.quotable));
      return ok(x);
    case "approve":
      if (x.status !== "escalated" || !x.draft_answer) return err(409, "there is no draft waiting for approval");
      if (x.escalation_reason === "needs_approval") d.approved_count = (d.approved_count ?? 0) + 1;
      Object.assign(x, { status: "resolved", answered_by: "approved", answer: x.draft_answer, draft_answer: "", answered_at: ago(0), published: Boolean(b.publish) });
      return ok(x);
    case "draft":
      if (!aiReady) return err(503, "AI drafts are not available right now");
      if (!d.ai_answers_wanted || !x.ai_ok) return err(409, "this reader was told that no AI answers here");
      Object.assign(x, { draft_answer: "Shading changed the nitrogen flow; plot 7 flooded in week 3 and was left out of figure 2. [N1]", sources: [{ ref: "N1", title: "Plot 7 was flooded", quotable: false }] });
      return ok({ ...x, repeats_private_note: true });
    case "publish":
      x.published = Boolean(b.published);
      return ok(x);
    case "save-note": return ok(saveNote(String(query.quotable) === "true"));
    case "dismiss":
      if (x.status !== "escalated") return err(400, "only waiting questions can be dismissed");
      x.status = "dismissed";
      return ok(x);
    case "ignore-asker":
      x.asker_ignored = Boolean(b.ignore);
      if (b.ignore && x.status === "escalated") x.status = "dismissed";
      return ok(x);
    case "report": return ok({ reported: true });
  }
  return { hit: false };
}

function publicDesk(slug: string, rest: string, b: Body): Res {
  const d = desks.find((x) => x.slug === slug);
  if (!d) return err(404, "desk not found");
  if (rest === "") return ok({ ...MOCK_DESK, ...view(d) } satisfies PublicDesk);
  if (rest === "/report") return ok({ report_id: "r1" });
  const mine = /^\/questions\/([^/]+)(\/check|\/withdraw)?$/.exec(rest);
  if (mine) {
    const a = asked.find((x) => x.question_id === mine[1]);
    if (!a) return err(404, "question not found");
    if (mine[2] === "/withdraw") asked = asked.filter((x) => x !== a);
    return ok(a);
  }
  if (rest !== "/ask") return { hit: false };
  const item: AskedItem = { slug, title: d.title, question_id: `a_new${++n}`, question: String(b.text), status: "escalated", answered: false, answer: "", answered_by: "", label: "",
    message: "Your question is with the author. Their answer will show here.", asked_at: ago(0), citations: [] };
  asked = [item, ...asked];
  return ok({ ...item, asker_token: `tok${n}`, similar: /15N|nitrogen/i.test(item.question ?? "") ? MOCK_DESK.top_questions : [] } satisfies AskResult);
}

export function frontdeskMock(method: string, path: string, body: unknown, _me: string, query: Body = {}): Res {
  if (!path.startsWith("/frontdesk/") || path.startsWith("/frontdesk/staff/")) return { hit: false };
  const b = (body ?? {}) as Body;
  if (path === "/frontdesk/asked") return ok({ items: asked, more: false });
  const pub = /^\/frontdesk\/public\/([^/]+)(\/.*)?$/.exec(path);
  if (pub) return publicDesk(decodeURIComponent(pub[1]!), pub[2] ?? "", b);
  if (path === "/frontdesk/desks/mine") return ok(desks.map(view));
  if (path === "/frontdesk/desks" && method === "POST") {
    const known = desks.find((x) => x.doi === b.identifier);
    if (known) return ok(view(known));
    const id = `desk_new${++n}`;
    desks = [{ ...MOCK_DESK, id, owner_id: "me", slug: `paper-${n}`, title: `Paper ${String(b.identifier)}`, doi: String(b.identifier), status: "pending_verification", role: "owner", accepting_questions: false,
      desk_owner: { display_name: "You", verified: false }, ai_ready: aiReady, ai_answers_wanted: false, approve_first: 5, approved_count: 0, digest: "instant", staff: [] }, ...desks];
    return ok(view(desks[0]!));
  }
  const m = /^\/frontdesk\/desks\/([^/]+)(\/.*)?$/.exec(path);
  const d = m && desks.find((x) => x.id === m[1]);
  if (!m) return { hit: false };
  const rest = m[2] ?? "";
  if (/^\/(verify|takedown|restore)$|\/hide$/.test(rest)) return { hit: false };  // moderators: staffqueues.ts
  if (!d) return err(404, "desk not found");
  if (rest === "") {
    if (method === "PATCH") Object.assign(d, b, b.ai_answers === undefined ? {} : { ai_answers_wanted: b.ai_answers });
    if (method === "DELETE") desks = desks.filter((x) => x !== d);
    return ok(method === "DELETE" ? { deleted: true } : view(d));
  }
  if (rest === "/stats") {
    const all = qs[d.id] ?? [];
    const by = (k: string) => all.filter((x) => x.answered_by === k).length;
    return ok({ asked: all.length, answered_by_desk: by("desk"), approved: by("approved"), answered_by_author: by("author"), escalated: 4, waiting_for_author: view(d).waiting,
      published: all.filter((x) => x.published).length, top_unanswered_themes: [{ term: "shading", count: 3 }, { term: "photographs", count: 1 }] });
  }
  if (rest === "/preview") return ok(/15N/i.test(String(b.text)) ? { answered: true, answer: "15N-ammonium sulphate, 5 mg per pot.", reason: "", confidence: "high", sources: ["15N labelling"] }
    : { answered: false, answer: "", reason: "no_notes", confidence: "none", sources: [] });
  if (rest === "/digest/send") return ok({ sent: view(d).waiting });
  if (rest === "/staff") {
    d.staff = [...(d.staff ?? []), { user_id: String(b.user_id), display_name: "New helper", accepted: false }];
    return ok(view(d));
  }
  if (rest === "/staff/accept") { Object.assign(d, { role: "helper", staff: [], digest: "instant", ai_answers_wanted: false }); return ok(view(d)); }
  const gone = /^\/staff\/([^/]+)$/.exec(rest);
  if (gone && method === "DELETE") {
    if (d.role !== "owner") { desks = desks.filter((x) => x !== d); return ok({ left: true }); }
    d.staff = (d.staff ?? []).filter((x) => x.user_id !== decodeURIComponent(gone[1]!));
    return ok(view(d));
  }
  const note = /^\/notes(?:\/([^/]+))?$/.exec(rest);
  if (note) {
    const list = notes[d.id] ?? [];
    if (method === "GET") return ok(list);
    if (method === "POST") { const x = { ...(b as unknown as Note), id: `n_new${++n}`, source_question_id: null, updated_at: ago(0) }; notes[d.id] = [x, ...list]; return ok(x); }
    const x = list.find((z) => z.id === note[1]);
    if (!x) return err(404, "note not found");
    if (method === "DELETE") { notes[d.id] = list.filter((z) => z !== x); return ok({ deleted: true }); }
    return ok(Object.assign(x, b, { updated_at: ago(0) }));
  }
  const all = qs[d.id] ?? [];
  if (rest === "/questions") {
    const from = Number(query.offset ?? 0);
    return ok(all.filter((x) => !query.status || x.status === query.status).slice(from, from + Number(query.limit ?? 50)));
  }
  const act = /^\/questions\/([^/]+)(?:\/([a-z-]+))?$/.exec(rest);
  const x = act && all.find((z) => z.id === act[1]);
  if (!act) return { hit: false };
  if (!x) return err(404, "question not found");
  return act[2] ? onQuestion(d, x, act[2], b, query) : ok(x);
}
