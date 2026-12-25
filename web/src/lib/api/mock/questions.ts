/** Mock of services/agora/modules/questions/router.py: a small believable forum. Enough of the server's behaviour to
 * try every screen (sorts, votes, accept, nested replies, communities); the real rules live on the server.
 * Tests: setMockQuestions({ answerError }) makes POST /posts answer 403 with that text (younger-member rule);
 * { listError } makes GET /questions fail; { voteError } makes every vote fail (to try the optimistic rollback). */
import type { Author, Post, QuestionBrief, QuestionFull, Vote } from "../questions";
import { communitiesMock, communityOf, isAdmin, isBanned, joined, resetCommunities } from "./questionsCommunities";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });

interface MQ { id: string; author: string; anonymous: boolean; title: string; body: string; fields: string[]; tags: string[];
  created: number; score: number; votes: Record<string, Vote>; status: QuestionBrief["status"]; accepted: string | null;
  following: Set<string>; community: string | null; removedReason?: string; saved?: Set<string> }
interface MP { id: string; q: string; author: string; anonymous: boolean; parent: string | null; depth: number; body: string;
  created: number; votes: Record<string, Vote>; status: Post["status"]; kind: Post["kind"]; removedReason?: string }

const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah", u_mira: "Mira Castell" };
const H = 3600_000;
const slug = (f: string) => f.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
let qs: MQ[] = [];
let ps: MP[] = [];
let opts: { answerError?: string; listError?: string; voteError?: string } = {};
let n = 0;

export function resetQuestions(): void {
  const now = Date.now();
  n = 0;
  resetCommunities();
  opts = {};
  qs = [
    { id: "q_bloom", author: "u_mira", anonymous: false, title: "How do you separate bloom timing from sensor drift in satellite chlorophyll?",
      body: "We see a ~9 day shift per degree of warming, but I worry part of it is sensor drift between missions.\nHow do you correct for it?",
      fields: ["Marine biology", "Remote sensing"], tags: ["chlorophyll", "satellites"], created: now - 5 * H, score: 14, votes: {}, status: "open", accepted: null, following: new Set(), community: "ocean-color" },
    { id: "q_imex", author: "u_lin", anonymous: false, title: "Is there a clean Julia IMEX scheme for stiff reaction terms?",
      body: "```julia\nusing DifferentialEquations\n```\nThe split I wrote blows up past dt = 0.01.", fields: ["Applied mathematics"],
      tags: ["julia", "numerics"], created: now - 26 * H, score: 6, votes: {}, status: "open", accepted: "p_imex1", following: new Set(), community: "julia-numerics" },
    { id: "q_anon", author: "u_sofia", anonymous: true, title: "How do I tell my PI that the main result does not replicate?",
      body: "Asking anonymously. Three reruns, same failure.", fields: ["Cell biology"], tags: ["replication"], created: now - 2 * H,
      score: 22, votes: {}, status: "open", accepted: null, following: new Set(), community: "replication" },
  ];
  ps = [
    { id: "p_bloom1", q: "q_bloom", author: "u_kwame", anonymous: false, parent: null, depth: 0, kind: "answer", created: now - 4 * H, votes: {}, status: "visible",
      body: "Cross-calibrate on the overlap years and keep only pixels both missions saw. The drift is mostly a blue-band offset." },
    { id: "p_bloom2", q: "q_bloom", author: "u_mira", anonymous: false, parent: "p_bloom1", depth: 1, kind: "reply", created: now - 3 * H, votes: {}, status: "visible",
      body: "How many overlap years did you need?" },
    { id: "p_bloom3", q: "q_bloom", author: "u_kwame", anonymous: false, parent: "p_bloom2", depth: 2, kind: "reply", created: now - 2 * H, votes: {}, status: "visible",
      body: "Two was enough for us, three is safer." },
    { id: "p_imex1", q: "q_imex", author: "u_ada", anonymous: false, parent: null, depth: 0, kind: "answer", created: now - 20 * H, votes: {}, status: "visible",
      body: "Use KenCarp4 from OrdinaryDiffEq with the reaction term as the stiff part." },
    // A deep back-and-forth (depth 1..8) so the thread layout can be checked at 320px.
    ...[
      "Does that keep the splitting error second order?", "Yes, it is an additive Runge-Kutta method of order 4.",
      "What tolerance did you use?", "abstol 1e-8, reltol 1e-6 worked for us.", "Did you need a custom Jacobian?",
      "No, the sparsity detection was enough.", "Thanks, that also fixed my dt problem.", "Glad it helped.",
    ].map((text, i): MP => ({ id: `p_imex_d${i + 1}`, q: "q_imex", author: i % 2 ? "u_ada" : i === 6 ? "u_kwame" : "u_lin", anonymous: i === 4,
      parent: i === 0 ? "p_imex1" : `p_imex_d${i}`, depth: i + 1, kind: "reply", created: now - (19 - i) * H, votes: {}, status: "visible", body: text })),
  ];
}
resetQuestions();

export function setMockQuestions(o: typeof opts): void {
  opts = { ...o };
}

const author = (uid: string, anon: boolean, me: string): Author =>
  anon && uid !== me ? { user_id: null, display_name: "Anonymous member", anonymous: true, mine: false }
    : { user_id: uid, display_name: NAMES[uid] ?? "Member", anonymous: anon, mine: uid === me };
const postScore = (p: MP) => Object.values(p.votes).reduce((a: number, v) => a + v, 0);
const iso = (t: number) => new Date(t).toISOString();

function brief(q: MQ, me: string): QuestionBrief {
  return {
    id: q.id, title: q.title, excerpt: q.body.replace(/```/g, " ").replace(/\s+/g, " ").trim().slice(0, 240), fields: q.fields,
    community: q.community ? { slug: q.community, name: communityOf(q.community)?.name ?? q.community } : null,
    communities: q.community ? [{ slug: q.community, name: communityOf(q.community)?.name ?? q.community }] : [],
    tags: q.tags, audience: "members", group: null, anonymous: q.anonymous, author: author(q.author, q.anonymous, me), status: q.status,
    answer_count: ps.filter((p) => p.q === q.id && p.kind === "answer" && p.status === "visible").length, score: q.score + (q.votes[me] ?? 0),
    answered: !!q.accepted, created_at: iso(q.created), last_activity_at: iso(q.created), edited_at: null, my_vote: q.votes[me] ?? 0,
    following: q.following.has(me) || q.author === me, saved: !!q.saved?.has(me), mine: q.author === me, removed_reason: q.status === "removed" ? q.removedReason ?? null : null,
  };
}

function tree(q: MQ, parent: string | null, me: string): Post[] {
  const admin = isAdmin(communityOf(q.community), me);
  return ps.filter((p) => p.q === q.id && p.parent === parent && (p.status !== "removed" || admin || p.author === me)).map((p): Post => ({
    id: p.id, kind: p.kind, parent_id: p.parent, depth: p.depth, body: p.status !== "deleted" ? p.body : "", status: p.status,
    author: p.status !== "deleted" ? author(p.author, p.anonymous, me) : null, score: postScore(p), my_vote: p.votes[me] ?? 0,
    accepted: q.accepted === p.id, created_at: iso(p.created), edited_at: null, mine: p.author === me,
    removed_reason: p.status === "removed" ? p.removedReason ?? null : null,
    can: { reply: q.status === "open" && p.status === "visible", edit: p.author === me && p.status === "visible", delete: p.author === me,
      vote: p.author !== me && p.status === "visible", accept: q.author === me && p.kind === "answer" && !p.parent, moderate: admin && p.status !== "deleted" },
    replies: tree(q, p.id, me),
  })).sort((a, b) => (Number(b.accepted) - Number(a.accepted)) || (b.score - a.score));
}

function full(q: MQ, me: string, extra: Partial<QuestionFull> = {}): QuestionFull {
  const top = tree(q, null, me);
  const mine = q.author === me;
  return { ...brief(q, me), body: q.body, accepted_post_id: q.accepted, comment_sort: "best",
    answers: top.filter((p) => p.kind === "answer"), replies: top.filter((p) => p.kind === "reply"),
    reply_anonymous: q.anonymous && mine ? "asker" : ps.some((p) => p.q === q.id && p.author === me && p.anonymous) ? "replied" : null,
    can: { answer: q.status === "open", reply: q.status === "open", edit: mine, close: mine, delete: mine, vote: !mine, accept: mine, follow: true, save: true,
      moderate: isAdmin(communityOf(q.community), me) },
    ...extra };
}

const hot = (q: MQ, me: string) => Math.log10(Math.max(Math.abs(brief(q, me).score), 1)) * Math.sign(brief(q, me).score) + q.created / 45_000_000;

export function questionsMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Res {
  if (!path.startsWith("/questions")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  const m = (re: RegExp) => path.match(re);
  const findQ = (id: string) => qs.find((q) => q.id === id && q.status !== "deleted");
  let r: RegExpMatchArray | null;
  if (method === "GET" && path === "/questions") {
    if (opts.listError) return err(500, opts.listError);
    let list = qs.filter((q) => q.status !== "deleted");
    const field = String(query.field ?? ""), tag = String(query.tag ?? ""), text = String(query.q ?? "").toLowerCase();
    if (query.scope === "mine") list = list.filter((q) => q.author === me);
    if (query.scope === "saved") list = list.filter((q) => q.saved?.has(me));
    if (query.scope === "following") list = list.filter((q) => q.following.has(me) || q.author === me);
    list = list.filter((q) => q.status !== "removed" || q.author === me);
    if (query.scope === "home") list = list.filter((q) => (communityOf(q.community) ? joined(communityOf(q.community)!, me) : false) || q.fields.includes("Marine biology"));
    if (query.c) {
      const c = communityOf(String(query.c));
      if (!c || c.status !== "approved") return err(404, "community not found");
      list = list.filter((q) => q.community === c.slug);
    }
    if (field) list = list.filter((q) => q.fields.some((f) => slug(f) === slug(field)));
    if (tag) list = list.filter((q) => q.tags.includes(tag));
    if (text) list = list.filter((q) => `${q.title} ${q.body}`.toLowerCase().includes(text));
    const sort = String(query.sort ?? "hot");
    if (sort === "unanswered") list = list.filter((q) => !ps.some((p) => p.q === q.id && p.kind === "answer"));
    const key = sort === "new" || sort === "unanswered" ? (q: MQ) => q.created : sort === "top" ? (q: MQ) => brief(q, me).score : (q: MQ) => hot(q, me);
    list = [...list].sort((a, c) => key(c) - key(a));
    return ok({ items: list.map((q) => brief(q, me)), next_cursor: null });
  }
  if (path.startsWith("/questions/communities") || path.startsWith("/questions/staff/communities")) {
    const counts = new Map<string, number>();
    for (const q of qs) if (q.community && q.status === "open") counts.set(q.community, (counts.get(q.community) ?? 0) + 1);
    const authorOf = (kind: string, id: string) => {
      const x = kind === "question" ? qs.find((q) => q.id === id) : ps.find((p) => p.id === id);
      if (!x) return null;
      const qq = kind === "question" ? (x as MQ) : qs.find((q) => q.id === (x as MP).q);
      return { author: x.author, anonymous: x.anonymous, community: qq?.community ?? null };
    };
    const setRemoved = (kind: string, id: string, removed: boolean, reason: string) => {
      const x = kind === "question" ? qs.find((q) => q.id === id) : ps.find((p) => p.id === id);
      if (!x) return;
      x.status = removed ? "removed" : kind === "question" ? "open" : "visible";
      x.removedReason = removed ? reason : undefined;
    };
    return communitiesMock(method, path, body, query, me, counts, authorOf, setRemoved);
  }
  if (method === "GET" && path === "/questions/similar") {
    const words = String(query.title ?? "").toLowerCase().split(/\W+/).filter((w) => w.length > 3);
    return ok({ items: qs.filter((q) => words.filter((w) => q.title.toLowerCase().includes(w)).length >= 2)
      .map((q) => ({ id: q.id, title: q.title, answer_count: brief(q, me).answer_count, answered: !!q.accepted })) });
  }
  if (method === "POST" && path === "/questions") {
    const title = String(b.title ?? "").trim();
    if (title.length < 10) return err(422, "the question needs a title of at least 10 characters");
    const c = b.community ? communityOf(String(b.community)) : undefined;
    if (b.community && (!c || c.status !== "approved")) return err(404, "community not found");
    if (isBanned(c, me)) return err(403, `you are banned from posting in a/${c!.slug}`);
    const q: MQ = { community: c?.slug ?? null, id: `q_new${++n}`, author: me, anonymous: !!b.anonymous, title, body: String(b.body ?? ""), fields: (b.fields as string[]) ?? [],
      tags: ((b.tags as string[]) ?? []).map((t) => t.toLowerCase()), created: Date.now(), score: 0, votes: {}, status: "open", accepted: null, following: new Set([me]) };
    qs.unshift(q);
    return ok(full(q, me));
  }
  if ((r = m(/^\/questions\/posts\/([^/]+)\/vote$/)) && method === "PUT") {
    const p = ps.find((x) => x.id === r![1]);
    if (!p) return err(404, "post not found");
    if (opts.voteError) return err(503, opts.voteError);
    p.votes[me] = b.value as Vote;
    return ok({ target_id: p.id, score: postScore(p), my_vote: b.value });
  }
  if ((r = m(/^\/questions\/posts\/([^/]+)\/report$/)) && method === "POST") return ok({ report_id: `rep_${++n}` });
  if ((r = m(/^\/questions\/posts\/([^/]+)$/))) {
    const p = ps.find((x) => x.id === r![1] && x.author === me);
    if (!p) return err(404, "post not found");
    if (method === "PATCH") { p.body = String(b.body ?? ""); return ok(full(findQ(p.q)!, me)); }
    if (method === "DELETE") { p.status = "deleted"; return ok(null); }
  }
  const qm = m(/^\/questions\/([^/]+)(?:\/(vote|accept|follow|save|posts|close|report))?$/);
  if (!qm) return { hit: false };
  const q = findQ(qm[1]!);
  if (!q) return err(404, "question not found");
  switch (`${method} ${qm[2] ?? ""}`) {
    case "GET ": return ok(full(q, me, { comment_sort: (query.sort as QuestionFull["comment_sort"]) ?? "best" }));
    case "PATCH ": Object.assign(q, { title: b.title ?? q.title, body: b.body ?? q.body, fields: b.fields ?? q.fields, tags: b.tags ?? q.tags }); return ok(full(q, me));
    case "DELETE ": q.status = "deleted"; return ok(null);
    case "PUT vote": if (opts.voteError) return err(503, opts.voteError); q.votes[me] = b.value as Vote; return ok({ target_id: q.id, score: brief(q, me).score, my_vote: b.value });
    case "PUT accept": q.accepted = (b.post_id as string | null) ?? null; return ok(full(q, me));
    case "PUT follow": if (b.on) q.following.add(me); else q.following.delete(me); return ok({ question_id: q.id, following: !!b.on });
    case "PUT save": q.saved = q.saved ?? new Set(); if (b.on) q.saved.add(me); else q.saved.delete(me); return ok({ question_id: q.id, saved: !!b.on });
    case "POST close": q.status = b.on ? "closed" : "open"; return ok(full(q, me));
    case "POST report": return ok({ report_id: `rep_${++n}` });
    case "POST posts": {
      if (opts.answerError) return err(403, opts.answerError);
      if (isBanned(communityOf(q.community), me)) return err(403, `you are banned from posting in a/${q.community}`);
      const parent = b.parent_id ? ps.find((p) => p.id === b.parent_id) : undefined;
      const p: MP = { id: `p_new${++n}`, q: q.id, author: me, anonymous: !!b.anonymous, parent: parent?.id ?? null, depth: parent ? Math.min(parent.depth + 1, 8) : 0,
        body: String(b.body ?? ""), created: Date.now(), votes: {}, status: "visible", kind: parent ? "reply" : (b.kind as MP["kind"]) ?? "answer" };
      ps.push(p);
      return ok(full(q, me, { post_id: p.id }));
    }
  }
  return { hit: false };
}
