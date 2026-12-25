/** In-memory mock of the Tickles routes. In this mock group two yes votes carry a proposal and one other member has
 * usually already said yes, so one click shows it joining the canon. */
import type { Branch, CanonEntry, Evidence, Proposal, Tickle } from "../tickles";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const DAY = 86_400_000;
const PAGE = 100;

interface Row { t: Tickle; canon: CanonEntry[]; branches: Branch[]; proposals: Proposal[]; evidence: Evidence[]; ratings: Record<string, number> }
const entry = (id: string, position: number, text: string, author_name: string): CanonEntry => ({ id, position, text, author_id: "u_lin", author_name,
  by_agent: false, parent_canon_id: null, branch_id: null, removed: false, hidden: false, revision: 1, history: [], created_at: new Date().toISOString() });
const words = (t: string): string => `${t.length}:${t.slice(0, 24)}`; // stands in for the server's fingerprint
const proposal = (id: string, text: string, extra: Partial<Proposal> = {}): Proposal => ({ id, text, version: words(text), entry_position: null, status: "open", close_reason: null, by_agent: false,
  proposer_name: "Lin Haoran", parent_canon_id: null, branch_id: null, branch_name: null, replaces_canon_id: null, yes: 1, no: 0, threshold: 2, member_count: 3,
  my_vote: null, expires_at: new Date(Date.now() + 14 * DAY).toISOString(), edited_at: null, can_vote: true, mine: false, can_remove: true, ...extra });

function seed(): Row[] {
  const t: Tickle = { id: "tk_1", group_id: "g_bayes", group_name: "Bayesian reading group", title: "Could we mine asteroids by 2060?", premise: "A thought experiment about what would have to be true.",
    kind: "scifi_real", visibility: "private", status: "open", created_by: "u_ada", is_member: true };
  return [{ t, canon: [entry("c_1", 1, "A robotic probe returns one kilogram of ore.", "Lin Haoran")], branches: [], ratings: { u_lin: 70 },
    proposals: [proposal("pp_1", "Ore refining happens in orbit, not on Earth.")],
    evidence: [{ id: "ev_1", url: "https://example.org/sample-return", title: "A sample return mission succeeded", note: "Small, but real.", direction: "toward", added_by: "u_lin", holds: 1, weak: 0, my_verdict: null }] }];
}
let rows = seed();
let next = 2;
export function resetTickles(): void { rows = seed(); next = 2; }

function detail(r: Row, me: string): Tickle {
  const scores = Object.values(r.ratings).sort((a, b) => a - b);
  const mid = scores.length >> 1;
  const median = scores.length ? (scores.length % 2 ? scores[mid]! : (scores[mid - 1]! + scores[mid]!) / 2) : null;
  return { ...r.t, canon: r.canon.slice(0, PAGE), canon_total: r.canon.length, canon_next: r.canon.length > PAGE ? r.canon[PAGE - 1]!.position : null, branches: r.branches, threshold: 2, member_count: 3, archived: r.t.status === "archived", can_manage: true, can_moderate: true,
    reality_meter: { median, count: scores.length }, my_rating: r.ratings[me] ?? null, evidence: r.evidence };
}

function accept(r: Row, p: Proposal): void {
  p.status = "accepted";
  p.close_reason = "threshold";
  p.can_vote = false;
  if (p.replaces_canon_id) {
    const c = r.canon.find((x) => x.id === p.replaces_canon_id);
    if (c) Object.assign(c, { history: [...c.history, { revision: c.revision, text: c.text, created_at: c.created_at }], revision: c.revision + 1, text: p.text });
    return;
  }
  let branch = p.branch_id;
  if (p.parent_canon_id) {
    branch = `br_${next++}`;
    const at = r.canon.find((c) => c.id === p.parent_canon_id)?.position ?? 0;
    r.branches.push({ id: branch, name: p.branch_name || `Alternative after entry ${at}`, from_canon_id: p.parent_canon_id });
  }
  r.canon.push({ ...entry(`c_${next++}`, r.canon.length + 1, p.text, p.proposer_name ?? "You"), parent_canon_id: p.parent_canon_id, branch_id: branch });
}

export function ticklesMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown> = {}): Res {
  if (path !== "/tickles" && !path.startsWith("/tickles/")) return { hit: false };
  const b = (body ?? {}) as Record<string, string>;
  if (path === "/tickles") {
    if (method === "GET") return ok({ items: rows.map((r) => r.t) });
    const t: Tickle = { id: `tk_${next++}`, group_id: b.group_id!, group_name: null, title: b.title!, premise: b.premise ?? "", kind: b.kind as Tickle["kind"],
      visibility: b.visibility as Tickle["visibility"], status: "open", created_by: me, is_member: true };
    rows.unshift({ t, canon: [], branches: [], proposals: [], evidence: [], ratings: {} });
    return ok(detail(rows[0]!, me));
  }
  if (path === "/tickles/report") return ok({ report_id: "rep_tk" });
  if (path === "/tickles/remove") {
    for (const r of rows) {
      r.proposals = r.proposals.filter((p) => p.id !== b.target_id);
      const c = r.canon.find((x) => x.id === b.target_id);
      if (c) Object.assign(c, { removed: true, text: "", history: [] });
    }
    return ok(undefined);
  }
  let m = /^\/tickles\/proposals\/([^/]+)(?:\/(vote|withdraw))?$/.exec(path);
  if (m) {
    const r = rows.find((x) => x.proposals.some((p) => p.id === m![1]));
    const p = r?.proposals.find((x) => x.id === m![1]);
    if (!r || !p) return err(404, "proposal not found");
    if (p.status !== "open") return err(409, "voting on this proposal is closed");
    if (m[2] === "withdraw") Object.assign(p, { status: "withdrawn", close_reason: "withdrawn", can_vote: false });
    else if (!m[2]) Object.assign(p, { text: b.text, version: words(b.text!), yes: 0, no: 0, my_vote: null, edited_at: new Date().toISOString() });
    else if (b.version && b.vote !== "clear" && b.version !== p.version) return err(409, "the words of this proposal changed; read it again before you vote");
    else {
      if (p.my_vote) p[p.my_vote] -= 1;
      p.my_vote = b.vote === "clear" ? null : (b.vote as "yes" | "no");
      if (p.my_vote) p[p.my_vote] += 1;
      if (p.yes >= p.threshold && p.yes > p.no) accept(r, p);
    }
    return ok(p);
  }
  m = /^\/tickles\/evidence\/([^/]+)(\/verdict)?$/.exec(path);
  if (m) {
    const r = rows.find((x) => x.evidence.some((e) => e.id === m![1]));
    const e = r?.evidence.find((x) => x.id === m![1]);
    if (!r || !e) return err(404, "evidence not found");
    if (method === "DELETE") { r.evidence = r.evidence.filter((x) => x !== e); return ok(undefined); }
    if (e.added_by === me) return err(403, "others weigh the links you added");
    if (e.my_verdict) e[e.my_verdict] -= 1;
    e.my_verdict = b.verdict as "holds" | "weak";
    e[e.my_verdict] += 1;
    return ok({ items: r.evidence });
  }
  if (path.startsWith("/tickles/moderation/")) return { hit: false }; // the staff queue mock answers
  m = /^\/tickles\/([^/]+)(?:\/(proposals|reality|evidence|canon))?$/.exec(path);
  const r = m && rows.find((x) => x.t.id === m![1]);
  if (!m || !r) return err(404, "tickle not found");
  if (!m[2]) {
    if (method === "GET") return ok(detail(r, me));
    if (method === "DELETE") {
      if (r.canon.length || r.proposals.length) return err(409, "others have added to it; archive it instead");
      rows = rows.filter((x) => x !== r);
      return ok(undefined);
    }
    const edit = body as { title?: string; premise?: string; visibility?: Tickle["visibility"]; archived?: boolean };
    const { archived, ...rest } = edit;
    Object.assign(r.t, rest, archived === undefined ? {} : { status: archived ? "archived" : "open" });
    return ok(detail(r, me));
  }
  if (m[2] === "canon") {
    const left = r.canon.filter((c) => c.position > Number(query.after ?? 0));
    return ok({ items: left.slice(0, PAGE), total: r.canon.length, next_after: left.length > PAGE ? left[PAGE - 1]!.position : null });
  }
  if (m[2] === "proposals") {
    if (method === "GET") return ok({ items: r.proposals.filter((p) => !query.status || p.status === query.status), next_offset: null });
    const p = proposal(`pp_${next++}`, b.text!, { yes: 0, proposer_name: "Ada Okafor", mine: true, parent_canon_id: b.parent_canon_id ?? null,
      branch_id: b.branch_id ?? null, branch_name: b.branch_name || null, replaces_canon_id: b.replaces_canon_id ?? null,
      entry_position: r.canon.find((c) => c.id === (b.replaces_canon_id ?? b.parent_canon_id))?.position ?? null });
    r.proposals.push(p);
    return ok(p);
  }
  if (m[2] === "reality") {
    r.ratings[me] = Number(b.score);
    return ok({ reality_meter: detail(r, me).reality_meter });
  }
  r.evidence.push({ id: `ev_${next++}`, url: b.url!, title: b.title!, note: b.note ?? "", direction: b.direction as Evidence["direction"], added_by: me, holds: 0, weak: 0, my_verdict: null });
  return ok({ items: r.evidence });
}
