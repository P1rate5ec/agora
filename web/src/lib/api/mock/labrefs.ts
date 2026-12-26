/** In-memory mock of /v1/labrefs (Two-Way References): the demo member asked about one lab, is asked about another. */
import type { Affiliation, Ask, Inquiry, Lab, Thread } from "../labrefs";

type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
const day = (d: number) => new Date(Date.now() + d * 86400_000).toISOString().slice(0, 10);
const DISCLAIMER = "Private conversation under one-off names.";

let labs: Lab[] = [];
let affiliations: Affiliation[] = [];
let inquiries: Inquiry[] = [];
let inbox: Ask[] = [];
let threads: Thread[] = [];
let reported: { id: string; reported_on: string; status: string }[] = [];
let freeText = false;
let n = 0;
/** Tests and demos: the separate switch for written messages. */
export function setLabrefsFreeText(on: boolean): void { freeText = on; }

export function resetLabrefs(): void {
  n = 0;
  freeText = false;
  const lab = (id: string, name: string, institution: string, open: boolean): Lab => ({ id, name, institution, institution_domain: "", open_for_questions: open });
  labs = [lab("lab_1", "Marin Lab", "University of Trieste", true), lab("lab_2", "Coastal Dynamics Group", "Institute of Ocean Science", true), lab("lab_3", "Tan Lab", "Eastern Technical University", false)];
  affiliations = [{ id: "af_1", lab_id: "lab_2", lab_name: "Coastal Dynamics Group", status: "former", evidence: "coauthorship", open_to_questions: true, verified: true }];
  inquiries = [{ id: "iq_1", lab: labs[0]!, lab_name: "Marin Lab", your_name: "Quiet Heron", status: "open", ends_on: day(20), threads: [{ id: "th_1", name: "Amber Fox", status: "open", answered: true }, { id: "th_2", name: "Misty Owl", status: "open", answered: false }] }];
  inbox = [{ invite_id: "iv_1", lab: labs[1]!, candidate: { pen_name: "Silver Hare", orcid_confirmed: true, same_institution: true }, title: "Silver Hare asks about Coastal Dynamics Group", status: "pending", answer_by: day(12) }];
  const asked = (id: string, name: string, answers: Thread["answers"]): Thread => ({ id, lab: labs[0]!, you: { pid: "p_me", role: "candidate" }, your_name: "Quiet Heron", title: `${name} · Marin Lab`,
    counterpart: { role: "member", pen_name: name, verified: "Agora checked that this person worked with this lab" }, answers, answers_editable: false, answers_passed_on: null, taken_back: false, free_text_open: false, status: "open", ends_on: day(11), disclaimer: DISCLAIMER, messages: [] });
  threads = [asked("th_1", "Amber Fox", { mentoring: 4, hours: 2, authorship_fairness: 5, would_join_again: "yes" }), asked("th_2", "Misty Owl", null)];
  reported = [{ id: "th_9", reported_on: day(-1), status: "open" }];
}
resetLabrefs();

const no = (status: number, error: string): Result => ({ hit: true, status, error });
const yes = (out: unknown = { ok: true }): Result => ({ hit: true, out });
const view = (t: Thread): Thread => ({ ...t, free_text_open: freeText && t.status === "open" && Boolean(t.answers) && !t.answers_editable });

export function labrefsMock(method: string, path: string, bodyRaw: unknown, _me: string, query: Record<string, unknown>): Result {
  if (!path.startsWith("/labrefs/")) return { hit: false };
  const body = (bodyRaw ?? {}) as Obj;
  const [kind, id, act, sub] = path.slice("/labrefs/".length).split("/").map(decodeURIComponent);
  if (kind === "labs") {
    if (!id && method === "GET") return yes(labs.filter((l) => `${l.name} ${l.institution}`.toLowerCase().includes(String(query.q ?? "").toLowerCase())));
    if (!id) {
      if (!/^\d{4}-?\d{4}-?\d{4}-?\d{3}[\dX]$/i.test(String(body.pi_orcid))) return no(400, "That does not look like an ORCID iD. It has 16 digits, like 0000-0002-1825-0097.");
      labs.push({ id: `lab_n${++n}`, name: String(body.name), institution: String(body.institution ?? ""), institution_domain: String(body.institution_domain ?? ""), open_for_questions: false });
      return yes(labs.at(-1));
    }
    const l = labs.find((x) => x.id === id);
    if (!l) return no(404, "not found");
    if (!act) return yes(l);
    if (act === "availability") {
      const reason = affiliations.some((a) => a.lab_id === id) ? "You are connected to this lab, so you cannot ask its former members here."
        : inquiries.some((i) => i.lab?.id === id) ? "You have already asked about this lab. You can ask again after 90 days."
        : l.open_for_questions ? "" : "Not enough former members can be asked yet to keep each of them anonymous.";
      return yes({ inquiry_allowed: !reason, reason });
    }
    if (body.evidence === "orcid_employment") return no(400, "could not verify this affiliation");
    affiliations = [...affiliations.filter((a) => a.lab_id !== id), { id: `af_n${++n}`, lab_id: id, lab_name: l.name, status: body.status as "former", evidence: "coauthorship", open_to_questions: body.open_to_questions !== false, verified: true }];
    return yes(affiliations.at(-1));
  }
  if (kind === "affiliations") {
    if (id === "me") return yes(affiliations);
    const a = affiliations.find((x) => x.id === id);
    if (!a) return no(404, "not found");
    if (method === "DELETE") { affiliations = affiliations.filter((x) => x !== a); return yes({ removed: true }); }
    a.open_to_questions = body.open_to_questions === true;
    return yes(a);
  }
  if (kind === "inquiries") {
    if (!id && method === "GET") return yes(inquiries);
    if (!id) {
      const l = labs.find((x) => x.id === body.lab_id);
      inquiries.unshift({ id: `iq_n${++n}`, lab: l ?? null, lab_name: l?.name ?? "", your_name: "Golden Finch", status: "open", ends_on: day(30), threads: [] });
      return yes(inquiries[0]);
    }
    const i = inquiries.find((x) => x.id === id);
    if (!i) return no(404, "not found");
    if (act === "close") { i.status = "closed"; i.threads.forEach((t) => { t.status = "closed"; }); }
    return yes(act ? { status: "closed" } : i);
  }
  if (kind === "inbox") return yes(inbox);
  if (kind === "invites") {
    const inv = inbox.find((x) => x.invite_id === id);
    if (!inv) return no(404, "not found");
    inbox = inbox.filter((x) => x !== inv);
    if (body.accept !== true) return yes({ status: "declined" });
    threads.push({ id: `th_n${++n}`, lab: inv.lab, you: { pid: "p_me", role: "member" }, your_name: "Copper Wren", title: inv.title, counterpart: { role: "candidate", ...inv.candidate }, answers: null, answers_editable: true, answers_passed_on: null,
      taken_back: false, free_text_open: false, status: "open", ends_on: day(16), disclaimer: DISCLAIMER, messages: [] });
    return yes({ status: "accepted", thread_id: threads.at(-1)!.id });
  }
  if (kind === "threads") {
    if (!id) return yes(threads.filter((t) => t.you.role === "member").map((t) => ({ id: t.id, lab_name: t.lab?.name ?? "", title: t.title, status: t.status, answered: Boolean(t.answers), ends_on: t.ends_on })));
    const t = threads.find((x) => x.id === id);
    if (!t) return no(404, "not found");
    if (act === "answers") { t.answers = body as Thread["answers"]; t.answers_passed_on = day(1); }
    if (act === "messages") { t.messages.push({ id: `ms_${++n}`, role: t.you.role, mine: true, body: String(body.body), day: day(0), waiting: t.you.role === "member" }); return yes({ id: `ms_${n}` }); }
    if (act === "end") { t.status = "closed"; t.answers_editable = false; if (body.take_back) t.answers = null; }
    if (act === "report" && body.close) t.status = "closed";
    return yes(act === "report" ? { reported: true } : view(t));
  }
  if (kind === "admin" && id === "threads") {
    if (!act) return yes(reported);
    if (sub === "close") { reported = reported.map((r) => (r.id === act ? { ...r, status: "closed" } : r)); return yes({ status: "closed" }); }
    return yes({ id: act, lab_name: "Marin Lab", lab_id: "lab_1", status: "open", answers: { mentoring: 1, would_join_again: "no" }, messages: [{ role: "candidate", body: "Tell me your name or I will find out.", day: day(-1) }] });
  }
  return { hit: false };
}
