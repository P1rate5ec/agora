/** Journals part of the publishing mock: one open journal the member edits, one that asks them onto its board. */
import type { BoardRole, Candidate, PolicyKey, SubmissionStatus } from "../publishing";
import { integrity, manuscripts, nameOf, type Obj, type Result } from "./publishing";

interface Jn { id: string; name: string; field: string; description: string; issn: string; policies: Record<PolicyKey, string>; status: string; board: { user_id: string; role: BoardRole; accepted: boolean }[] }
interface Sub { id: string; journal_id: string; manuscript_id: string; status: SubmissionStatus; origin: string; doi: string | null; created_at: string; published_at: string | null;
  decisions: Obj[]; agreed: string[] }

const KEYS: PolicyKey[] = ["peer_review", "ai_use", "conflict_of_interest", "corrections", "ethics"];
const TODO = "TODO: write COPE-aligned policy (a human editorial board must approve it)";
const WRITTEN: Record<PolicyKey, string> = {
  peer_review: "Every paper has at least two open reviews before a decision.", ai_use: "Say which AI tools you used and for what. AI is never an author.",
  conflict_of_interest: "Editors and reviewers step back when they know the authors well.", corrections: "Errors are corrected in public, with the date and the reason.",
  ethics: "Studies with people or animals name the board that approved them." };
let journals: Jn[] = [];
let subs: Sub[] = [];
let n = 0;

export function resetPublishingJournals(): void {
  n = 0;
  const m = (user_id: string, role: BoardRole, accepted = true) => ({ user_id, role, accepted });
  journals = [
    { id: "jn_ocean", name: "Open Ocean Notes", field: "Oceanography", description: "Short, reviewed notes about the sea.", issn: "2049-3630", policies: { ...WRITTEN }, status: "active",
      board: [m("u_ada", "editor_in_chief"), m("u_kwame", "handling_editor"), m("u_mira", "board_member")] },
    { id: "jn_new", name: "Letters on Uncertainty", field: "Statistics", description: "", issn: "0000-0000", policies: Object.fromEntries(KEYS.map((k) => [k, TODO])) as Record<PolicyKey, string>, status: "setup",
      board: [m("u_ada", "board_member", false)] },
  ];
  subs = [{ id: "sub_1", journal_id: "jn_ocean", manuscript_id: "ms_far", status: "selected", origin: "author", doi: null, created_at: new Date(Date.now() - 86400_000).toISOString(), published_at: null, decisions: [], agreed: [] }];
}
const ACTIVE = ["selected", "revise", "accepted"];
export const openSubmission = (msId: string) => subs.find((s) => s.manuscript_id === msId && ACTIVE.includes(s.status));

const FAR = { id: "ms_far", title: "Light under melting ice", abstract: "How much light reaches the water when sea ice melts early.", authors: ["Li Wei"], doi: "10.5072/zenodo.880",
  content: "# Light under melting ice\n\nWe measured light under the ice at **four** stations.\n\n- Two stations were snow free.\n- Two were not." };
const paperOf = (id: string) => manuscripts().find((m) => m.id === id);
const titleOf = (id: string) => paperOf(id)?.title ?? FAR.title;
const problems = (j: Jn) => [...(j.board.some((b) => b.accepted && b.role === "editor_in_chief") ? [] : ["needs an editor in chief"]),
  ...(j.board.filter((b) => b.accepted).length >= 3 ? [] : ["needs at least 3 board members (real, respected researchers: human check)"]),
  ...(KEYS.some((k) => j.policies[k].startsWith("TODO")) ? ["COPE-style policies still placeholders"] : []), ...(j.issn === "0000-0000" ? ["ISSN is a placeholder"] : [])];
const base = (s: Sub) => ({ id: s.id, journal_id: s.journal_id, journal_name: journals.find((j) => j.id === s.journal_id)?.name ?? "", manuscript_id: s.manuscript_id, manuscript_title: titleOf(s.manuscript_id),
  status: s.status, origin: s.origin, doi: s.doi, doi_status: s.doi ? "test" : "none", is_test: !!s.doi, created_at: s.created_at, published_at: s.published_at });
const authorsOf = (s: Sub) => paperOf(s.manuscript_id)?.authors.map((a) => a.name) ?? FAR.authors;
const full = (s: Sub, me = "") => ({ i_agreed: s.agreed.includes(nameOf(me)), ...base(s), decisions: s.decisions, consents: authorsOf(s).map((name) => ({ name, agreed: s.agreed.includes(name) })) });

function view(j: Jn, me: string) {
  const mine = j.board.find((b) => b.user_id === me);
  const person = (b: Jn["board"][number]) => ({ ...b, display_name: nameOf(b.user_id) });
  return { id: j.id, name: j.name, field: j.field, description: j.description, issn: j.issn, issn_is_placeholder: j.issn === "0000-0000", policies: j.policies, status: j.status, activation_problems: problems(j),
    board: j.board.filter((b) => b.accepted).map(person), invited: mine?.accepted ? j.board.filter((b) => !b.accepted).map(person) : [], my_role: mine?.accepted ? mine.role : null, my_invitation: mine && !mine.accepted ? mine.role : null,
    statement: "Agora is not a recognised publisher; this journal is not indexed or accredited.", can_edit: mine?.accepted && mine.role === "editor_in_chief", is_admin: false,
    articles: subs.filter((s) => s.journal_id === j.id && s.status === "published").map((s) => ({ ...base(s), abstract: paperOf(s.manuscript_id)?.abstract ?? FAR.abstract, authors: authorsOf(s) })) };
}

export function journalsMock(method: string, p: string, b: Obj, me: string): Result {
  const ok = (out?: unknown): Result => ({ hit: true, out: out ?? null });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  if (p.startsWith("/manuscripts/")) return ok(subs.filter((s) => s.manuscript_id === p.split("/")[2]).map((s) => full(s, me)));
  if (p === "/journals") {
    if (method === "GET") return ok(journals.map((j) => ({ id: j.id, name: j.name, field: j.field, description: j.description, status: j.status, issn: j.issn === "0000-0000" ? null : j.issn,
      articles: subs.filter((s) => s.journal_id === j.id && s.status === "published").length, my_role: j.board.find((x) => x.user_id === me)?.role ?? null, my_invitation_open: j.board.some((x) => x.user_id === me && !x.accepted) })));
    return { hit: false };  // created by staff: mock/staffqueues.ts
  }
  const [, , jid, part, sid, act] = p.split("/");
  const j = journals.find((x) => x.id === jid);
  if (!j) return method === "GET" ? err(404, "journal not found") : { hit: false };
  if (!part) { if (method === "PATCH") { const { policies, ...rest } = b; Object.assign(j, rest); j.policies = { ...j.policies, ...(policies as object) }; } return ok(view(j, me)); }
  if (part === "board") {
    if (sid === "answer") { const x = j.board.find((y) => y.user_id === me); if (x && b.accept) x.accepted = true; else j.board = j.board.filter((y) => y !== x); return ok(); }
    if (method === "DELETE") { j.board = j.board.filter((x) => x.user_id !== sid); if (problems(j).length && j.status === "active") j.status = "paused"; return ok(); }
    j.board.push({ user_id: String(b.user_id), role: b.role as BoardRole, accepted: false });
    return ok(view(j, me));
  }
  if (part === "activate") { if (b.issn) j.issn = String(b.issn); if (problems(j).length) return err(409, `journal cannot be activated: ${problems(j).join("; ")}`); j.status = "active"; return ok(view(j, me)); }
  if (part === "candidates") {
    const out: Candidate[] = manuscripts().filter((m) => m.status === "reviewed" && m.doi && !openSubmission(m.id)).map((m) => ({ id: m.id, title: m.title, abstract: m.abstract, doi: m.doi!, is_test: true, keywords: m.keywords, authors: m.authors.map((a) => a.name) }));
    return ok(out);
  }
  if (part === "submit" || (part === "submissions" && !sid)) {
    if (method === "GET") return ok(subs.filter((s) => s.journal_id === j.id).map(base));
    if (part === "submissions" && paperOf(String(b.manuscript_id))?.authors.some((a) => a.user_id === me)) return err(403, "you must recuse yourself: you are too close to this paper to take part");
    const s: Sub = { id: `sub_n${++n}`, journal_id: j.id, manuscript_id: String(b.manuscript_id), status: "selected", origin: part === "submit" ? "author" : "editor", doi: null, created_at: new Date().toISOString(), published_at: null, decisions: [], agreed: [] };
    subs.unshift(s);
    return ok(full(s));
  }
  const s = subs.find((x) => x.id === sid);
  if (!s) return err(404, "submission not found");
  if (act === "decision") {
    s.decisions = [...s.decisions, { editor_id: me, editor_name: nameOf(me), decision: b.decision, reasoning: b.reasoning, date: new Date().toISOString().slice(0, 10) }];
    s.status = ({ accept: "accepted", reject: "rejected", revise: "revise" } as const)[b.decision as "accept"];
    if (s.manuscript_id === "ms_far" && s.status === "accepted") s.agreed = [...FAR.authors];
    return ok(full(s));
  }
  if (act === "consent") { s.agreed.push(nameOf(me)); return ok({ ok: true }); }
  if (act === "resubmit") { s.status = "selected"; return ok(full(s)); }
  if (act === "withdraw") { s.status = "withdrawn"; return ok(full(s)); }
  if (act === "publish") { s.status = "published"; s.published_at = new Date().toISOString(); s.doi = `10.5072/agora.article.${s.id}`; const m = paperOf(s.manuscript_id); if (m) m.status = "published"; return ok(full(s)); }
  const m = paperOf(s.manuscript_id);
  if (m?.authors.some((a) => a.user_id === me)) return err(403, "you must recuse yourself: you are too close to this paper to take part");
  const role = j.board.find((x) => x.user_id === me)?.role;
  return ok({ ...full(s), can: [...(["selected", "revise"].includes(s.status) && role !== "board_member" ? ["decide"] : []), ...(s.status === "accepted" && full(s).consents.every((c) => c.agreed) && role === "editor_in_chief" ? ["publish"] : [])],
    integrity: { ...integrity(manuscripts()[0]!), external: { similarity: { status: "not_configured" }, paper_mill: { status: "not_configured" } } },
    reviews: [{ id: "rv_far", manuscript_id: s.manuscript_id, round: 1, recommendation: "minor", summary: "Careful measurements and a clear message.", strengths: "Four stations over one season.", weaknesses: "Snow depth is only estimated.", comments: "",
      signed: false, reviewer_alias: "Reviewer 1", doi: null, doi_status: "none", seal_id: null, mine: false, date: s.created_at.slice(0, 10), orcid_credit: null, responses: [] }],
    paper: { title: titleOf(s.manuscript_id), abstract: m?.abstract ?? FAR.abstract, format: "markdown", doi: m?.doi ?? FAR.doi, license: "CC-BY-4.0", authors: authorsOf(s), version: 1, content: m?.versions.at(-1)?.content ?? FAR.content, references: [] } });
}
