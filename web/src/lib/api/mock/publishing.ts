/** In-memory mock of /v1/publishing: manuscripts, posting and peer review, with the server's rules for who can do what
 * now (`can`). Journals: publishingJournals.ts. The member (u_ada) starts with a draft, a posted paper in review, a
 * reviewed paper and two invitations to review other people's work. */
import type { Can, Deposit, Manuscript, ManuscriptStatus, Review, ReviewDraft, Version } from "../publishing";
import { journalsMock, openSubmission, resetPublishingJournals } from "./publishingJournals";

export type Obj = Record<string, unknown>;
export type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
export interface Ms {
  id: string; group_id: string; title: string; abstract: string; format: "markdown" | "latex"; keywords: string[]; license: string;
  funding: string[]; references: string[]; status: ManuscriptStatus; doi: string | null; round: number; withdrawn_reason: string;
  updated_at: string; authors: { user_id: string; name: string; roles: string[]; source: string; confirmed_version: string | null }[];
  versions: (Version & { content: string })[]; deposits: Deposit[]; figures: { id: string; filename: string; width: number; height: number }[];
  invited: { user_id: string; display_name: string; withdrawn: boolean; round: number }[]; reviews: Review[]; badges: Obj[];
}
interface Inv { id: string; manuscript_id: string; round: number; status: string; anonymous: boolean; due_at: string; manuscript_title: string;
  created_at: string; why: string; abstract: string; keywords: string[]; doi: string; authors: string[]; draft: ReviewDraft | null; content: string; references: string[]; reviews: Review[]; reviewer: string }

const PEOPLE: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah", u_li: "Li Wei", u_mira: "Mira Castell" };
const GROUPS: Record<string, string> = { g_bayes: "Bayesian Methods Reading Group", g_plankton: "Plankton Modelling" };
export const nameOf = (id: string) => PEOPLE[id] ?? "Agora member";
const STATEMENT = "Posting a preprint is open publication, not a patent, not legal advice, not a peer-review guarantee.";
const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString();
const hash = (t: string) => { let h = 7; for (const c of t) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h.toString(16).padStart(8, "0").repeat(8); };

const TEXT_1 = `# Spring blooms arrive earlier in warmer years

## Question

Do plankton blooms in the North Atlantic start earlier when the winter was warm, and can a simple model say by how much?

## Methods

We compared **24 years** of satellite chlorophyll data with an agent-based model. Each agent is one *patch* of water.

1. Fit the model on the first 16 years.
2. Predict the bloom date of the last 8 years.
3. Compare with the observed dates.

## Results

Blooms start 3.1 days earlier for each degree of winter warming. The model is within 5 days of the observed date in 7 of 8 years.`;
const TEXT_2 = `${TEXT_1}

## Limits

- The satellite record has gaps in cloudy months.
- Only one ocean basin was studied.`;
const THEIRS = `# Noise shapes the edge of a growing pattern

Small random changes at the edge of a growing colony decide which pattern wins.

## Model

We use a reaction-diffusion model on a growing disc. See \`simulate.jl\` in the shared code.

> Growth is slow compared with the reaction, so the pattern can follow the edge.

## Findings

- Below a critical noise level the stripes stay in place.
- Above it the stripes break into spots within 40 generations.`;

let list: Ms[] = [];
let invs: Inv[] = [];
let n = 0;
const uid = (p: string) => `${p}_${++n}`;
export const manuscripts = () => list;

export function version(content: string, number: number, note: string, by = "Ada Okafor", at = day(-6 + number)): Version & { content: string } {
  return { id: uid("ver"), number, sha256: hash(content), seal_id: null, doi: null, is_test: false, note, created_at: at, created_by_name: by, words: content.split(/\s+/).filter(Boolean).length, content };
}
function blank(over: Partial<Ms>): Ms {
  return { id: uid("ms"), group_id: "g_bayes", title: "", abstract: "", format: "markdown", keywords: [], license: "CC-BY-4.0", funding: [], references: [],
    status: "draft", doi: null, round: 1, withdrawn_reason: "", updated_at: day(-1), authors: [], versions: [], deposits: [], figures: [], invited: [], reviews: [], badges: [], ...over };
}
export function review(over: Partial<Review>): Review {
  return { id: uid("rev"), manuscript_id: "", round: 1, recommendation: "minor", summary: "", strengths: "", weaknesses: "", comments: "", signed: true, doi: null,
    doi_status: "none", seal_id: null, mine: false, date: day(-2).slice(0, 10), orcid_credit: null, responses: [], ...over };
}
function posted(m: Ms, doi: string) {
  const v = m.versions.at(-1)!;
  v.doi = m.doi = doi;
  v.is_test = true;
  for (const a of m.authors) a.confirmed_version = v.id;
  m.deposits.push({ id: uid("dep"), manuscript_id: m.id, version_id: v.id, target: "zenodo", target_name: "Zenodo", status: "published", doi, is_test: true, error: "", package: null, created_at: v.created_at, statement: STATEMENT });
}
const author = (id: string, roles: string[]) => ({ user_id: id, name: nameOf(id), roles, source: "manual", confirmed_version: null });

export function resetPublishing(): void {
  n = 0;
  const draft = blank({ id: "ms_draft", title: "Which counts are really zero? A guide to sparse data", format: "markdown", updated_at: day(0),
    authors: [author("u_ada", ["Conceptualization", "Writing - original draft"])], versions: [version("# Which counts are really zero?\n\nMany single-cell tables are mostly zeros.", 1, "First outline")] });
  const ready = blank({ id: "ms_ready", group_id: "g_plankton", title: "A small float network for coastal seas", status: "ready", abstract: "Twelve low-cost floats measured temperature and light in a coastal sea for one summer.",
    authors: [author("u_kwame", ["Software"]), author("u_ada", ["Methodology"])], versions: [version("# A small float network\n\nWe describe twelve low-cost floats.", 1, "", "Kwame Mensah")] });
  ready.authors[0]!.confirmed_version = ready.versions[0]!.id;
  const inReview = blank({ id: "ms_review", title: "Spring blooms arrive earlier in warmer years", status: "under_review", updated_at: day(-2),
    abstract: "Warm winters bring plankton blooms forward by three days per degree, and a simple agent-based model predicts the date.", keywords: ["plankton", "phenology"],
    references: ["Okafor A. (2023) Bayesian calibration of plankton models. doi:10.5555/agora.0002"],
    authors: [author("u_ada", ["Conceptualization", "Software"]), author("u_lin", ["Formal analysis"])],
    versions: [version(TEXT_1, 1, "First version"), version(TEXT_2, 2, "Added limits")] });
  posted(inReview, "10.5072/zenodo.1042");
  inReview.invited = [{ user_id: "u_kwame", display_name: nameOf("u_kwame"), withdrawn: false, round: 1 }, { user_id: "u_li", display_name: nameOf("u_li"), withdrawn: false, round: 1 }];
  inReview.reviews = [review({ manuscript_id: "ms_review", signed: false, reviewer_alias: "Reviewer 1", recommendation: "minor",
    summary: "A clear study with a useful, simple model. The main claim is supported.", strengths: "Long record; honest test on held-out years.",
    weaknesses: "Only one basin. The gaps in cloudy months deserve a sensitivity check.", comments: "Please report the error bars for each of the eight years." })];
  const done = blank({ id: "ms_done", title: "Priors that survive a second look", status: "reviewed", updated_at: day(-9), abstract: "How to choose a prior you can defend when a colleague asks why.",
    authors: [author("u_ada", ["Writing - original draft"])], versions: [version("# Priors that survive a second look\n\nState the prior before the data.", 1, "")] });
  posted(done, "10.5072/zenodo.1007");
  done.reviews = [review({ manuscript_id: "ms_done", reviewer_id: "u_mira", reviewer_name: nameOf("u_mira"), recommendation: "accept", summary: "Practical and short. I would hand this to a new student.", doi: "10.5072/agora.review.1", doi_status: "test" })];
  list = [draft, ready, inReview, done];
  const inv = (over: Partial<Inv>): Inv => ({ id: uid("inv"), manuscript_id: "ms_other", round: 1, status: "invited", anonymous: false, due_at: day(19), manuscript_title: "", created_at: day(-2),
    why: "", abstract: "", keywords: [], doi: "10.5072/zenodo.990", authors: [], draft: null, content: THEIRS, references: [], reviews: [], reviewer: "u_ada", ...over });
  invs = [
    inv({ id: "inv_new", manuscript_title: "Noise shapes the edge of a growing pattern", authors: ["Lin Haoran"], why: "You know agent-based models at the edge of a population.", abstract: "Random changes at the edge of a growing colony decide which pattern wins.", keywords: ["pattern formation"] }),
    inv({ id: "inv_open", manuscript_id: "ms_other2", manuscript_title: "Counting cells that are not there", status: "accepted", anonymous: true, due_at: day(5), authors: ["Sofía Ramírez"], abstract: "A model for zero-heavy count tables.",
      draft: { recommendation: "", summary: "The model separates true zeros from missed ones.", strengths: "", weaknesses: "", comments: "" } }),
  ];
  resetPublishingJournals();
}

/** The server's `can`, in short: what this member may do now. */
function allowed(m: Ms, me: string): Can[] {
  const s = m.status, latest = m.versions.at(-1), a = m.authors.find((x) => x.user_id === me), sub = openSubmission(m.id);
  const pending = m.authors.some((x) => x.confirmed_version !== latest?.id);
  const can: Can[] = [];
  if (s === "draft" || s === "ready") {
    can.push("edit", "set_authors", "delete");
    if (s === "ready") can.push("reopen"); else if (!missing(m).length) can.push("mark_ready");
    if (a) can.push("step_down");
  }
  if (["draft", "ready"].includes(s)) can.push("add_version");
  if (a && !["draft", "withdrawn"].includes(s) && latest) {
    if (a.confirmed_version !== latest.id) can.push("confirm");
    if (!["accepted", "published"].includes(s) && !latest.doi && !pending) can.push("post");
  }
  if (["preprint_posted", "under_review", "reviewed"].includes(s) && !sub) can.push("invite");
  if (s === "under_review") can.push("close_round");
  if (s === "reviewed" && (!sub || sub.status === "revise")) can.push("revise");
  if (a && s === "reviewed" && !sub && latest?.doi) can.push("submit_journal");
  if (a && m.doi && !["published", "withdrawn"].includes(s)) can.push("withdraw");
  if (m.doi && s !== "withdrawn") can.push("claim_badge");
  if (s !== "withdrawn") can.push("figures");
  return can;
}
const missing = (m: Ms) => [...(m.versions.length ? [] : ["text"]), ...(m.abstract.trim() ? [] : ["abstract"]), ...(m.authors.length ? [] : ["authors"])] as Manuscript["missing"];

function view(m: Ms, me: string): Manuscript {
  const latest = m.versions.at(-1)?.id;
  const authors = m.authors.map(({ confirmed_version, ...a }) => ({ ...a, confirmed: !!latest && confirmed_version === latest }));
  return { id: m.id, group_id: m.group_id, group_name: GROUPS[m.group_id] ?? "Your group", title: m.title, abstract: m.abstract, format: m.format, keywords: m.keywords, license: m.license,
    funding: m.funding, references: m.references, status: m.status, doi: m.doi, is_test: !!m.doi, round: m.round, withdrawn_reason: m.withdrawn_reason, authors,
    versions: m.versions.map(({ content: _c, ...v }) => { void _c; return v; }), statement: STATEMENT, approval: hash(JSON.stringify([m.title, m.abstract, m.license, m.format, m.references, latest, m.authors.map((a) => [a.user_id, a.roles])])), waiting_for: authors.filter((a) => !a.confirmed).map((a) => a.name),
    missing: m.status === "draft" ? missing(m) : [], me: { member: true, author: m.authors.some((a) => a.user_id === me), orcid_consent: false }, can: allowed(m, me), deposits: m.deposits,
    zenodo_ready: true, doi_ready: true, orcid_ready: true, journals_enabled: true };
}
const row = (m: Ms, me: string) => {
  const v = view(m, me);
  return { id: m.id, title: m.title, status: m.status, license: m.license, format: m.format, round: m.round, group_id: m.group_id, group_name: v.group_name, doi: m.doi, is_test: !!m.doi, updated_at: m.updated_at,
    version: m.versions.length, authors: m.authors.map((a) => a.name), confirmed: v.authors.filter((a) => a.confirmed).length, i_am_author: v.me.author, needs_my_confirmation: v.can.includes("confirm") };
};

function diff(a: string, b: string, from: number, to: number) {
  const x = a.split("\n"), y = b.split("\n"), inY = new Set(y), inX = new Set(x);
  const lines = [...x.filter((l) => !inY.has(l)).map((text) => ({ op: "del", text })), ...y.map((text) => ({ op: inX.has(text) ? "same" : "add", text }))];
  return { old: from, new: to, too_long: false, lines, added: lines.filter((l) => l.op === "add").length, removed: lines.filter((l) => l.op === "del").length };
}
function backToDraft(m: Ms) {
  if (m.status === "ready") m.status = "draft";
  for (const a of m.authors) a.confirmed_version = null;
}
const parts = (b: Obj) => ({ summary: String(b.summary ?? ""), strengths: String(b.strengths ?? ""), weaknesses: String(b.weaknesses ?? ""), comments: String(b.comments ?? "") });
const invRow = (i: Inv) => ({ id: i.id, manuscript_id: i.manuscript_id, round: i.round, status: i.status, anonymous: i.anonymous, due_at: i.due_at, manuscript_title: i.manuscript_title, has_draft: !!i.draft, created_at: i.created_at });

export function publishingMock(method: string, path: string, body: unknown, me: string, query: Obj = {}): Result {
  if (/^\/ledger\/groups\/[^/]+\/contributions$/.test(path) && method === "GET") return { hit: true, out: [{ id: "c1", subject_id: "bloom-timing", kind: "code", status: "confirmed", description: "Bloom model", group_id: "g_bayes" }] };
  if (!path.startsWith("/publishing/") || path === "/publishing/admin/journals") return { hit: false };
  const b = (body ?? {}) as Obj;
  const ok = (out?: unknown): Result => ({ hit: true, out: out ?? null });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  const p = path.slice("/publishing".length);
  if (p.startsWith("/journals") || p.endsWith("/submissions")) return journalsMock(method, p, b, me);
  if (p === "/manuscripts") {
    if (method === "GET") return ok([...list].sort((x, y) => y.updated_at.localeCompare(x.updated_at)).map((m) => row(m, me)));
    const m = blank({ title: String(b.title), group_id: String(b.group_id), format: b.format as "markdown", license: String(b.license ?? "CC-BY-4.0"), updated_at: day(0) });
    list.unshift(m);
    return ok(view(m, me));
  }
  if (p === "/invitations/mine") return ok(invs.map(invRow));
  let q = /^\/invitations\/([^/]+)(\/\w+)?$/.exec(p);
  if (q) return invitation(method, invs.find((i) => i.id === q![1]), q[2] ?? "", b, ok, err);
  q = /^\/reviews\/([^/]+)\/responses$/.exec(p);
  if (q) {
    const r = list.flatMap((m) => m.reviews).find((x) => x.id === q![1]);
    if (!r) return err(404, "review not found");
    r.responses.push({ id: uid("rsp"), author_id: me, author_name: nameOf(me), text: String(b.text), date: day(0).slice(0, 10) });
    return ok({});
  }
  q = /^\/manuscripts\/([^/]+)(?:\/(.*))?$/.exec(p);
  const m = q && list.find((x) => x.id === decodeURIComponent(q![1]!));
  if (!q || !m) return err(404, "manuscript not found");
  return manuscript(method, m, q[2] ?? "", b, me, query, ok, err);
}

type Ok = (out?: unknown) => Result;
type Err = (status: number, error: string) => Result;

function invitation(method: string, i: Inv | undefined, sub: string, b: Obj, ok: Ok, err: Err): Result {
  if (!i) return err(404, "invitation not found");
  if (sub === "/respond") {
    if (i.status !== "invited" && !(i.status === "accepted" && !b.accept)) return err(409, `invitation is ${i.status}`);
    i.status = b.accept ? "accepted" : "declined";
    i.anonymous = !!b.accept && (i.anonymous || !!b.anonymous);
    if (!b.accept) i.draft = null;
    return ok(invRow(i));
  }
  if (sub === "/manuscript") return ["accepted", "submitted"].includes(i.status) ? ok({ title: i.manuscript_title, abstract: i.abstract, format: "markdown", doi: i.doi, round: i.round, version: 1, content: i.content, references: i.references, keywords: i.keywords }) : err(404, "accept the invitation first");
  if (sub === "/draft") { i.draft = b as unknown as ReviewDraft; return ok(); }
  if (sub === "/review") {
    if (i.status !== "accepted") return err(409, `invitation is ${i.status}`);
    const signed = !!b.signed && !i.anonymous;
    const r = review({ manuscript_id: i.manuscript_id, round: i.round, recommendation: b.recommendation as Review["recommendation"], ...parts(b), signed, mine: true, date: day(0).slice(0, 10),
      reviewer_id: i.reviewer, reviewer_name: nameOf(i.reviewer), ...(signed ? {} : { reviewer_alias: "Reviewer 1" }), doi_status: "pending" });
    i.reviews = [r];
    i.status = "submitted";
    i.draft = null;
    return ok(r);
  }
  return ok({ ...invRow(i), why: i.why, abstract: i.abstract, keywords: i.keywords, doi: i.doi, authors: i.authors, draft: i.draft, round_open: true, doi_ready: true, orcid_ready: true, reviews: i.reviews });
}

function manuscript(method: string, m: Ms, sub: string, b: Obj, me: string, query: Obj, ok: Ok, err: Err): Result {
  const latest = m.versions.at(-1);
  const save = (out?: unknown) => { m.updated_at = day(0); return ok(out ?? view(m, me)); };
  if (sub === "") {
    if (method === "DELETE") { list = list.filter((x) => x !== m); return ok(); }
    if (method === "PATCH") { Object.assign(m, Object.fromEntries(Object.entries(b).filter(([, v]) => v !== undefined))); backToDraft(m); return save(); }
    return ok(view(m, me));
  }
  const bits = sub.split("/");
  switch (bits[0]) {
    case "withdraw": m.status = "withdrawn"; m.withdrawn_reason = String(b.reason); return save();
    case "versions": {
      if (method === "GET") {
        const v = m.versions.find((x) => x.number === Number(bits[1]));
        return v ? ok({ ...v, format: m.format }) : err(404, "version not found");
      }
      if (latest?.content === b.content) return err(409, "this is the same text as the newest version");
      const v = version(String(b.content), m.versions.length + 1, String(b.note ?? ""), nameOf(me), day(0));
      m.versions.push(v);
      backToDraft(m);
      return save({ id: v.id, number: v.number, sha256: v.sha256 });
    }
    case "diff": {
      const [x, y] = [query.old, query.new].map((k) => m.versions.find((v) => v.number === Number(k)));
      return x && y ? ok(diff(x.content, y.content, x.number, y.number)) : err(404, "version not found");
    }
    case "authors":
      if (bits[1] === "sync") {
        const rows = (b.manual as { user_id: string; roles: string[] }[] | undefined) ?? [{ user_id: "u_ada", roles: ["Software"] }, { user_id: "u_lin", roles: ["Formal analysis"] }];
        m.authors = rows.map((r) => ({ ...author(r.user_id, r.roles), source: b.manual ? "manual" : "ledger" }));
        backToDraft(m);
        return save(view(m, me).authors);
      }
      if (bits[1] === "confirm") {
        const a = m.authors.find((x) => x.user_id === me);
        if (!a || !latest || b.version_id !== latest.id) return err(409, "the text changed since you opened it; read the newest version first");
        a.confirmed_version = latest.id;
        return save({ user_id: me });
      }
      m.authors = m.authors.filter((a) => a.user_id !== me);
      backToDraft(m);
      return save(null);
    case "ready": m.status = "ready"; return save();
    case "reopen": backToDraft(m); return save();
    case "preprint": {
      if (b.target === "zenodo") { posted(m, `10.5072/zenodo.${2000 + n}`); if (m.status === "ready") m.status = "preprint_posted"; return save(m.deposits.at(-1)); }
      const name = { arxiv: "arXiv", biorxiv: "bioRxiv", medrxiv: "medRxiv" }[String(b.target)] ?? "arXiv";
      const d: Deposit = { id: uid("dep"), manuscript_id: m.id, version_id: latest!.id, target: b.target as Deposit["target"], target_name: name, status: "package_prepared", doi: null, is_test: false, error: "", created_at: day(0), statement: STATEMENT,
        package: { target: String(b.target), files: {}, metadata: { title: m.title, creators: m.authors.map((a) => ({ name: a.name })) }, checklist: [`Create or sign in to your own ${name} account.`, "Upload the text and the details from this package.", "Paste the identifier you receive back into Agora."], statement: "This is a prepared package, not a submission." } };
      m.deposits.push(d);
      return save(d);
    }
    case "deposits": {
      const d = m.deposits.find((x) => x.id === bits[1]);
      if (!d) return err(404, "deposit not found");
      if (method === "DELETE") { d.status = "cancelled"; d.package = null; return save(null); }
      d.status = "published"; d.doi = m.doi = latest!.doi = String(b.identifier); d.package = null;
      if (m.status === "ready") m.status = "preprint_posted";
      return save(d);
    }
    case "badges":
      if (method === "GET") return ok([...(m.reviews.length ? [{ kind: "peer_reviewed", evidence: { reviews: m.reviews.map((r) => ({ review_id: r.id })) }, evidence_sha256: hash(m.id), seal_id: null, at: day(-1) }] : []), ...m.badges]);
      m.badges.push({ kind: b.kind, evidence: { url: b.url, registry_checked: true }, evidence_sha256: hash(String(b.url)), seal_id: null, at: day(0) });
      return ok({});
    case "figures":
      if (method === "GET") return ok(m.figures);
      if (method === "DELETE") { m.figures = m.figures.filter((f) => f.id !== bits[1]); return ok(); }
      m.figures.push({ id: uid("fig"), filename: (b.file as File | undefined)?.name ?? "figure.png", width: 800, height: 600 });
      return ok(m.figures.at(-1));
    case "integrity": return latest ? ok(integrity(m)) : err(409, "no version to screen");
    case "reviewers": return ok({ candidates: [{ user_id: "u_mira", display_name: nameOf("u_mira"), score: 0.8, why: "Studies plankton blooms with field data.", other_field: false },
      { user_id: "u_sofia", display_name: nameOf("u_sofia"), score: 0.6, why: "Uses Bayesian models for sparse counts.", other_field: true }].filter((c) => !m.invited.some((i) => i.user_id === c.user_id) && !m.authors.some((a) => a.user_id === c.user_id)), excluded_count: 1 });
    case "invitations":
      if (method === "GET") { const now = m.invited.filter((i) => i.round === m.round); const done = m.reviews.filter((r) => r.round === m.round).length;
        return ok({ round: m.round, invited: now.length, reviews_in: done, waiting: m.status === "under_review" && now.filter((i) => !i.withdrawn).length > done, invited_by_me: m.invited.map(({ round: _r, ...i }) => { void _r; return i; }) }); }
      if (method === "DELETE") { for (const i of m.invited) if (i.user_id === bits[1]) i.withdrawn = true; return ok(); }
      if (m.authors.some((a) => a.user_id === b.reviewer_id)) return err(409, "authors cannot review their own paper");
      if (m.invited.some((i) => i.user_id === b.reviewer_id && !i.withdrawn)) return err(409, "you already invited this person");
      m.invited = [...m.invited.filter((i) => i.user_id !== b.reviewer_id), { user_id: String(b.reviewer_id), display_name: nameOf(String(b.reviewer_id)), withdrawn: false, round: m.round }];
      m.status = "under_review";
      return save({ id: uid("inv") });
    case "reviews": return ok(m.reviews);
    case "close-round": m.status = m.reviews.length ? "reviewed" : "preprint_posted"; for (const r of m.reviews) if (r.doi_status === "none") { r.doi_status = "test"; r.doi = `10.5072/agora.review.${r.id}`; } return save();
    case "revision":
      m.versions.push(version(String(b.content), m.versions.length + 1, String(b.note ?? ""), nameOf(me), day(0)));
      m.round += 1;
      m.status = m.invited.length ? "under_review" : "preprint_posted";
      for (const i of m.invited) i.round = m.round;
      return save();
  }
  return err(404, `Mock: no route for ${method} manuscripts/${sub}`);
}

export function integrity(m: Ms) {
  return { similarity: { status: "ok", compared_with: 3, max_overlap: 0.12, matches: [{ manuscript_id: "ms_done", same_group: true, title: "Priors that survive a second look", contained: 0.12 }] },
    figures: { status: "ok", count: m.figures.length, duplicates: [] },
    references: { status: "ok", flags: [], count: m.references.length, with_doi: m.references.length, invalid_dois: [], duplicates: [], self_citations: 1, self_citation_ratio: m.references.length ? 1 : 0 }, flags: [], scope: "local" };
}
resetPublishing();
