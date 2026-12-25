/** In-memory mock of /handover routes (shapes match services/agora/modules/handover). */
import type { GroupHandover, Handover, Listing, Offer, Project, Turn } from "../handover";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
type Body = Record<string, unknown>;

export const MOCK_QUESTIONS = [
  "What were you working on in this group, and what state is each piece in?",
  "Where do the files, data, code and notes live, and how are they organised?",
  "What is unfinished or blocked, and what would the next three steps be?",
  "Who outside the group should the group keep in touch with?",
  "What did you learn the hard way that the next person should know?",
  "Is there anything you would like credit for, or want to keep working on?",
];

interface State { handovers: Handover[]; documents: Record<string, GroupHandover[]>; projects: Project[]; offers: Offer[]; board: Listing[]; next: number }

function fresh(id: string, group_id: string): Handover {
  return {
    id, group_id, group_name: "Your group", title: "Handover notes for your group", status: "open",
    progress: { answered: 0, total: MOCK_QUESTIONS.length }, current: 0, current_question: MOCK_QUESTIONS[0]!, saved_answer: "",
    turns: [{ n: 0, q: MOCK_QUESTIONS[0]!, a: null, kind: "base" }], ai: { allowed: false, available: true, reason: null },
    draft: null, draft_by_ai: false, version: 0, versions: [], filed: null,
  };
}

function seed(): State {
  return {
    handovers: [], documents: {}, next: 1,
    projects: [],
    offers: [{ id: "of_1", status: "terms_proposed", teaser: "A group has a stalled project that needs: cryo-EM", skills: ["cryo-EM"],
      credit_offered: "Second authorship", terms: "Second author on the paper and named on the dataset.", terms_version: 1 }],
    board: [{ id: "bd_1", teaser: "A group has a stalled project that needs: R, mixed models", skills: ["R", "mixed models"],
      credit_offered: "Co-authorship", my_status: null }],
  };
}
let st = seed();
export function resetHandover(): void { st = seed(); }

function ask(h: Handover, value: string | null): void {
  const turn = h.turns[h.current!]!;
  turn.a = value ?? "";
  turn.skipped = !value;
  h.saved_answer = "";
  h.progress.answered += 1;
  const next = h.turns.length < MOCK_QUESTIONS.length ? h.turns.length : null;
  if (next !== null) h.turns.push({ n: next, q: MOCK_QUESTIONS[next]!, a: null, kind: "base" } as Turn);
  h.current = next;
  h.current_question = next === null ? null : h.turns[next]!.q;
}

function newVersion(h: Handover, text: string, source: "ai" | "answers" | "edit"): void {
  h.version += 1;
  h.draft = text;
  h.draft_by_ai = source === "ai";
  h.versions.unshift({ version: h.version, source });
}

function interviewRoute(method: string, id: string, rest: string, body: Body): Res {
  const h = st.handovers.find((x) => x.id === id);
  if (!h) return err(404, "handover not found");
  const versions = /^versions\/(\d+)\/restore$/.exec(rest);
  if (method === "GET" && !rest) return ok(h);
  if (method === "DELETE" && !rest) {
    st.handovers = st.handovers.filter((x) => x.id !== id);
    return ok({ deleted: true });
  }
  if (rest === "ai") h.ai.allowed = Boolean(body.use_ai);
  else if (rest === "saved" || rest === "answer" || rest === "skip") {
    if (h.current === null || (body.turn !== undefined && body.turn !== h.current)) return err(409, "no open question");
    if (rest === "saved") {
      h.saved_answer = String(body.text);
      return ok({ saved: true });
    }
    ask(h, rest === "skip" ? null : String(body.text));
  } else if (rest.startsWith("turns/")) h.turns[Number(rest.slice(6))]!.a = String(body.text);
  else if (rest === "draft" && method === "POST") {
    const said = h.turns.filter((t) => t.a).map((t) => `## ${t.q}\n\n${t.a}`);
    if (!said.length) return err(400, "answer at least one question first");
    newVersion(h, [`# Handover for ${h.group_name}`, ...said].join("\n\n"), h.ai.allowed ? "ai" : "answers");
    h.status = h.status === "open" ? "review" : h.status;
  } else if (rest === "draft") newVersion(h, String(body.text), "edit");
  else if (versions) newVersion(h, h.draft ?? "", "edit");
  else if (rest === "decide") {
    if (!body.approve) h.status = "declined";
    else {
      h.status = "approved";
      h.filed = { version: h.version, text: h.draft ?? "" };
      st.documents[h.group_id] = [{ id: h.id, author: "You", title: "Handover from you", document: h.draft ?? "", draft_by_ai: h.draft_by_ai, can_remove: true }];
    }
  } else return { hit: false };
  return ok(h);
}

function projectRoute(pid: string, rest: string, body: Body): Res {
  const p = st.projects.find((x) => x.id === pid);
  if (!p) return err(404, "project not found");
  if (rest === "match") {
    p.offered_count += 1;
    p.matches.push({ id: `m_${st.next++}`, user_id: "u_lin", name: "Lin", status: "interested", terms: null });
    return ok({ ...p, new_offers: 1 });
  }
  if (rest === "close") p.status = "closed";
  else if (rest === "reopen") p.status = "open";
  else {
    const m = /^matches\/([^/]+)\/(terms|decline)$/.exec(rest);
    const match = p.matches.find((x) => x.id === m?.[1]);
    if (!m || !match) return err(404, "match not found");
    if (m[2] === "terms") Object.assign(match, { status: "terms_proposed", terms: String(body.terms) });
    else p.matches = p.matches.filter((x) => x !== match);
  }
  return ok(p);
}

export function handoverMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/handover/")) return { hit: false };
  const b = (body ?? {}) as Body;
  const p = path.slice("/handover/".length);
  if (p === "interviews" && method === "GET") {
    return ok(st.handovers.map((h) => ({ id: h.id, group_id: h.group_id, group_name: h.group_name, title: h.title, status: h.status, progress: h.progress, filed: Boolean(h.filed) })));
  }
  if (p === "interviews") {
    if (b.person_id) return ok({ requested: true, person: "Lin" });
    let h = st.handovers.find((x) => x.group_id === b.group_id && (x.status === "open" || x.status === "review"));
    if (!h) st.handovers.push((h = fresh(`hv_${st.next++}`, String(b.group_id))));
    return ok(h);
  }
  let m = /^interviews\/([^/]+)\/?(.*)$/.exec(p);
  if (m) return interviewRoute(method, m[1]!, m[2]!, b);
  m = /^groups\/([^/]+)\/handovers\/?([^/]*)$/.exec(p);
  if (m) {
    if (method === "DELETE") {
      st.documents[m[1]!] = [];
      const h = st.handovers.find((x) => x.id === m![2]);
      if (h) Object.assign(h, { filed: null, status: "review" });
      return ok({ removed: true });
    }
    return ok(st.documents[m[1]!] ?? []);
  }
  m = /^groups\/([^/]+)\/stalled$/.exec(p);
  if (m) {
    if (method === "GET") return ok(st.projects.filter((x) => x.group_id === m![1]));
    if (!b.rights_confirmed) return err(400, "confirm that you may offer this work");
    const made: Project = {
      id: `pr_${st.next++}`, group_id: m[1]!, title: String(b.title), summary: String(b.summary ?? ""), skills: (b.skills as string[]) ?? [],
      credit_offered: String(b.credit_offered), status: "open", on_board: Boolean(b.on_board), offered_count: 0, matches: [], can_manage: true,
    };
    st.projects.unshift(made);
    return ok(made);
  }
  m = /^stalled\/([^/]+)\/(.+)$/.exec(p);
  if (m) return projectRoute(m[1]!, m[2]!, b);
  if (p === "board") return ok(st.board);
  m = /^board\/([^/]+)\/offer$/.exec(p);
  if (m) {
    const listing = st.board.find((x) => x.id === m![1]);
    if (!listing) return err(404, "listing not found");
    listing.my_status = "interested";
    const offer: Offer = { id: `of_${st.next++}`, status: "interested", teaser: listing.teaser, skills: listing.skills, credit_offered: listing.credit_offered, terms: null, terms_version: 0 };
    st.offers.unshift(offer);
    return ok(offer);
  }
  if (p === "offers") return ok(st.offers);
  m = /^offers\/([^/]+)\/(interest|accept)$/.exec(p);
  if (m) {
    const o = st.offers.find((x) => x.id === m![1]);
    if (!o) return err(404, "offer not found");
    if (m[2] === "interest") o.status = b.interested ? "interested" : "declined";
    else if (b.accept) {
      Object.assign(o, { status: "agreed", title: "Zebrafish imaging screen", summary: "Half the plates are imaged.", group_name: "Imaging lab", contact: { user_id: "u_lin", display_name: "Lin" } });
    } else Object.assign(o, { status: "interested", terms: null });
    return ok(o);
  }
  return { hit: false };
}
