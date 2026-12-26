/** In-memory mock of the Idea Market routes (shapes match the backend). The other side of a match answers and signs by
 * itself a moment after you do, so originator, scorer and builder can all be walked with one member. */
import { PUBLIC_WARNING, type Idea, type IdeaMatch, type IdeaTerms, type MyScore } from "../ideamarket";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
type Obj = Record<string, unknown>;
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const ok = (out: unknown): Res => ({ hit: true, out });
const DAY = 86_400_000;
export const PARTNER_MS = 1500;
const NOTICE = "Ideas alone are generally not legally protectable. This is not legal advice.";
const TERMS: IdeaTerms = { revenue_share_pct: 5, years: 5, cap_minor: null, credit: true, note: "", amount_minor: null, currency: "USD", credit_share_pct: null };

type I = Idea & { full: string; given: Record<string, Omit<MyScore, "current"> & { version: number }>; owner_id: string; version: number; terms: IdeaTerms };
type M = Omit<IdeaMatch, "role" | "idea"> & { terms: IdeaTerms; movesAt?: number; terms_by: string; read: number };
interface State { ideas: I[]; matches: M[]; n: number }
const iso = (ms: number) => new Date(ms).toISOString();

function agreementOf(i: I, t: IdeaTerms): string {
  const cur = t.currency ?? "USD";
  const amt = (m: number) => `${(m / 100).toLocaleString("en-US", { minimumFractionDigits: 2 })} ${cur}`;
  return ["AGORA IDEA AGREEMENT (template v2, not lawyer-reviewed)", `Idea: "${i.title}" (sealed fingerprint ${i.sha256}, seal ${i.seal_id}).`,
    "1. The originator reveals the full idea to the builder after both have signed.",
    "2. The builder uses the idea only to build the product or work discussed, and keeps it confidential.",
    t.revenue_share_pct ? `3. Revenue share: ${t.revenue_share_pct}% of net revenue from that product or work for ${t.years} years from first revenue, ${t.cap_minor ? `capped at ${amt(t.cap_minor)} in total` : "no cap"}.` : "3. Revenue share: none.",
    `4. Credit: ${t.credit === false ? "none" : "the originator is credited as the source of the idea"}${t.credit_share_pct ? `, with ${t.credit_share_pct}% of the credit for the result (everyone's credit adds up to 100%)` : ""}.`,
    `5. One-off payment: ${t.amount_minor ? `${amt(t.amount_minor)}, paid once by the builder to the originator through an Agora Deal Card` : "none"}.`,
    "6. No equity, shares, options or other securities are granted or promised.",
    "7. This agreement is not exclusive: the originator may make agreements with other builders.",
    "8. The builder may ask once for an automatic comparison of the idea with their own earlier work. An AI model in a closed session reads both and answers only yes, no or cannot say; the texts are erased after it.",
    "9. Ideas alone are generally not legally protectable; this agreement is a contract between the two signers, its enforceability depends on their jurisdictions, and Agora is not a party, does not hold funds and does not give legal advice.",
    ...(t.note ? [`Note agreed by both: ${t.note}`] : [])].join("\n");
}
/** Not a real hash: enough to tell two texts apart. */
const fakeSha = (s: string) => { let h = 5381; for (const c of s) h = ((h * 33) ^ c.charCodeAt(0)) >>> 0; return h.toString(16).padStart(8, "0").repeat(8); };

function newIdea(id: string, owner_id: string, title: string, teaser: string, full: string, fields: string[], terms: Partial<IdeaTerms>, at: number): I {
  return { id, owner_id, title, teaser, full, fields, terms: { ...TERMS, ...terms }, status: "sealed", seal_id: `seal_${id}`, sha256: fakeSha(full), version: 1, prior_art: null, given: {}, created_at: iso(at) };
}
function newMatch(id: string, i: I, builder_id: string, status: string, pitch: string): M {
  const agreement = agreementOf(i, i.terms);
  return { id, status, idea_id: i.id, owner_id: i.owner_id, builder_id, pitch, terms: { ...i.terms }, terms_by: i.owner_id, agreement, agreement_sha256: fakeSha(agreement), overlap_check: "skipped", overlap: null,
    owner_signed: false, builder_signed: false, can_read_full_text: false, deal_id: null, deal_state: null, expires_at: iso(Date.now() + 30 * DAY), created_at: iso(Date.now()), read: 0 };
}
function seed(): State {
  const now = Date.now();
  const score = (novelty: number, specificity: number, feasibility: number, note = "") => ({ novelty, specificity, feasibility, note, version: 1, updated_at: iso(now - DAY) });
  const ideas = [
    newIdea("idea_1", "u_sofia", "Self-healing field notebooks", "Paper notebooks that notice a smudged or torn entry and rebuild it from the pages around it.", "Print a faint parity pattern in the margin of every page, so that any lost line can be computed from the two neighbouring pages after a phone scan.", ["Ecology", "Materials science"], { amount_minor: 50_000, currency: "EUR" }, now - 2 * DAY),
    newIdea("idea_2", "u_kwame", "Quieter lab fume hoods", "Cuts the noise of an existing hood by about half without new ducts.", "Serrate the sash edge at one tenth of the gap height.", ["Physics", "Acoustics"], { cap_minor: 2_000_000 }, now - 6 * DAY),
    newIdea("idea_3", "u_ada", "Plankton counts from ferry windows", "Turns ordinary ferry crossings into a daily plankton survey.", "Mount a cheap line-scan camera behind the existing seawater intake window and trigger it with the ship's GPS.", ["Ecology", "Oceanography"], { amount_minor: 120_000 }, now - 4 * DAY),
    newIdea("idea_4", "u_lin", "A calmer peer-review queue", "Reviewers get fewer, better-matched requests, and editors wait less.", "Let reviewers publish the week they are free, then run a stable matching once a week.", ["Mathematics", "Metascience"], { revenue_share_pct: 0, credit_share_pct: 30 }, now - 9 * DAY),
  ];
  ideas[0]!.given = { u_lin: score(4, 3, 4), u_kwame: score(5, 3, 3) };
  ideas[2]!.given = { u_sofia: score(4, 4, 5, "Have you thought about fouling on the window after a few weeks at sea?"), u_kwame: score(3, 4, 4) };
  const signed = { ...newMatch("match_3", ideas[1]!, "u_ada", "signed", "I have a workshop and two hoods to test on."), owner_signed: true, builder_signed: true };
  return { ideas, n: 10, matches: [
    newMatch("match_1", ideas[2]!, "u_lin", "proposed", "I run the ferry-monitoring programme for our institute and can mount a prototype on two ships this spring. I would also handle the image classification."),
    { ...newMatch("match_2", ideas[3]!, "u_ada", "invited", "") }, signed] };
}
let st: State | null = null;
const state = () => (st ??= seed());
export function resetIdeaMarket(): void { st = null; }
/** Tests: let the other side of every match move now. */
export function mockBuilderMoves(): void { for (const m of state().matches) if (m.movesAt) m.movesAt = 1; }

function scores(i: I) {
  const rows = Object.values(i.given).filter((s) => s.version === i.version);
  const avg = (k: "novelty" | "specificity" | "feasibility") => (rows.length ? Math.round((rows.reduce((a, r) => a + r[k], 0) / rows.length) * 100) / 100 : null);
  const [n, s, f] = [avg("novelty"), avg("specificity"), avg("feasibility")];
  return { count: rows.length, novelty: n, specificity: s, feasibility: f, overall: rows.length ? Math.round(((n! + s! + f!) / 3) * 100) / 100 : null };
}
const card = (i: I) => { const { full: _f, given: _g, ...rest } = i; return { ...rest, scores: scores(i) }; };
const scoreOut = (i: I, s: I["given"][string]): MyScore => ({ novelty: s.novelty, specificity: s.specificity, feasibility: s.feasibility, note: s.note, current: s.version === i.version, updated_at: s.updated_at });
const hidden = (i: I) => i.status === "withdrawn" || i.status === "private";
const live = (m: M) => ["invited", "proposed", "accepted", "signed"].includes(m.status);

function detail(i: I, me: string) {
  const mine = i.owner_id === me;
  const m = state().matches.find((x) => x.idea_id === i.id && x.builder_id === me && live(x));
  const open = mine || m?.status === "signed";
  if (!mine && open && m) m.read += 1;
  const why = m && m.status !== "invited" ? "you are a builder on this idea, so you cannot also score it" : null;
  return { ...card(i), full_text: open ? i.full : null, full_text_visible: open, secret_code: open ? fakeSha(`code of ${i.id}`) : null, public_warning: PUBLIC_WARNING, notice: NOTICE, matching_enabled: true, mine,
    ...(mine ? {} : { my_score: i.given[me] ? scoreOut(i, i.given[me]) : null, can_score: !why, score_block: why }) };
}
const DEALS: Record<string, string> = {};
function out(m: M, me: string) {
  const i = state().ideas.find((x) => x.id === m.idea_id)!;
  if (m.movesAt && Date.now() >= m.movesAt) {
    m.movesAt = undefined;
    if (m.status === "proposed" && m.owner_id !== me) m.status = "accepted";
    else if (m.status === "accepted") { m[m.owner_id === me ? "builder_signed" : "owner_signed"] = true; settle(m, i); }
  }
  const { read, terms_by, movesAt: _x, ...rest } = m;
  const owner = m.owner_id === me;
  return { ...rest, idea: card(i), role: owner ? "owner" : "builder", terms_by_me: terms_by === me, can_read_full_text: m.status === "signed", overlap_available: true, payments_available: true,
    deal_state: m.deal_id ? DEALS[m.deal_id] ?? "proposed" : null, notice: NOTICE, ...(owner && m.status === "signed" ? { reads: { count: read, first_at: read ? iso(Date.now()) : null } } : {}) };
}
function settle(m: M, i: I) { if (m.owner_signed && m.builder_signed) { m.status = "signed"; m.expires_at = null; if (i.status === "sealed") i.status = "matched"; } }

export function ideaMarketMock(method: string, path: string, body: unknown, me: string, query: Obj = {}): Res {
  if (!path.startsWith("/ideamarket/")) return { hit: false };
  const s = state();
  const b = (body ?? {}) as Obj;
  const words = (t: string) => t.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  const copied = (pub: string, secret: string) => {
    const p = words(pub), all = ` ${words(secret).join(" ")} `;
    for (let k = 0; k + 8 <= p.length; k++) { const run = p.slice(k, k + 8).join(" "); if (all.includes(` ${run} `)) return run; }
    return null;
  };
  if (path === "/ideamarket/leak-check") return ok({ copied: copied(String(b.public), String(b.full_text)) });
  if (path === "/ideamarket/scores/mine") return ok({ items: s.ideas.filter((i) => i.given[me]).map((i) => ({ idea: card(i), score: scoreOut(i, i.given[me]!) })) });
  if (path === "/ideamarket/ideas" && method === "GET") {
    const find = String(query.q ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    let rows = s.ideas.filter((i) => (query.mine ? i.owner_id === me : !hidden(i)));
    if (query.for_me) rows = rows.filter((i) => i.owner_id !== me && i.fields.some((f) => ["Ecology", "Oceanography"].includes(f)));
    if (query.field) rows = rows.filter((i) => i.fields.some((f) => f.toLowerCase() === String(query.field).toLowerCase()));
    rows = rows.filter((i) => find.every((w) => `${i.title} ${i.teaser}`.toLowerCase().includes(w)));
    rows = [...rows].sort((x, y) => (query.sort === "score" ? (scores(y).overall ?? 0) - (scores(x).overall ?? 0) : String(y.created_at).localeCompare(String(x.created_at))));
    return ok({ items: rows.map(card), next_cursor: null, notice: NOTICE, matching_enabled: true });
  }
  if (path === "/ideamarket/ideas" && method === "POST") {
    if (b.publish && b.acknowledge_disclosure !== true) return err(409, PUBLIC_WARNING);
    const terms = (b.terms ?? {}) as Partial<IdeaTerms>;
    const i = newIdea(`idea_${++s.n}`, me, String(b.title), String(b.teaser), String(b.full_text), (b.fields as string[]) ?? [], terms, Date.now());
    if (!b.publish) i.status = "private";
    s.ideas.unshift(i);
    return ok(detail(i, me));
  }
  if (path === "/ideamarket/matches" && method === "GET") {
    return ok({ items: s.matches.filter((m) => (m.owner_id === me || m.builder_id === me) && (!query.idea_id || m.idea_id === query.idea_id)).map((m) => out(m, me)) });
  }
  let r = /^\/ideamarket\/matches\/([^/]+)(?:\/(accept|decline|withdraw|terms|sign|overlap|deal))?$/.exec(path);
  if (r) {
    const m = s.matches.find((x) => x.id === r![1]);
    if (!m || (m.owner_id !== me && m.builder_id !== me)) return err(404, "match not found");
    const i = s.ideas.find((x) => x.id === m.idea_id)!;
    const owner = m.owner_id === me;
    if (method === "GET") return ok(out(m, me));
    const open = ["invited", "proposed", "accepted"].includes(m.status);
    switch (r[2]) {
      case "accept": if (!owner) return err(403, "only the idea's originator can do this"); m.status = "accepted"; break;
      case "decline": case "withdraw":
        if (!open) return err(409, `match is ${m.status}`);
        m.status = r[2] === "decline" ? "declined" : "withdrawn"; m.owner_signed = m.builder_signed = false; m.movesAt = undefined; break;
      case "terms": {
        if (m.status === "signed") return err(409, "the terms are fixed once both have signed");
        m.terms = { ...TERMS, ...(b.terms as IdeaTerms) }; m.terms_by = me; m.owner_signed = m.builder_signed = false;
        m.agreement = agreementOf(i, m.terms); m.agreement_sha256 = fakeSha(m.agreement); break;
      }
      case "sign":
        if (m.status !== "accepted") return err(409, "the originator must accept the match before the Idea Agreement can be signed");
        if (b.agreement_sha256 !== m.agreement_sha256) return err(409, "the agreement has changed since you opened it; read it again before you sign");
        m[owner ? "owner_signed" : "builder_signed"] = true; settle(m, i);
        if (String(m.status) !== "signed") m.movesAt = Date.now() + PARTNER_MS;
        break;
      case "overlap":
        if (owner) return err(403, "only the builder can submit existing work for the overlap check");
        if (m.status !== "signed") return err(409, "the overlap check runs only after both sides have signed the Idea Agreement");
        if (m.overlap_check === "done") return err(409, "the overlap check has already run for this match");
        m.overlap_check = "done"; m.overlap = { q1: "no" }; break;
      case "deal":
        if (m.status !== "signed") return err(409, "both sides must sign the Idea Agreement before a Deal Card is created");
        if (!m.terms.amount_minor) return err(409, "the signed agreement has no one-off payment");
        m.deal_id = m.deal_id ?? "deal_1"; break;
      default: return { hit: false };
    }
    return ok(out(m, me));
  }
  r = /^\/ideamarket\/ideas\/([^/]+)(?:\/(withdraw|publish|reopen|report|prior-art|scores|builders|invite|interest))?$/.exec(path);
  const i = r ? s.ideas.find((x) => x.id === r![1]) : undefined;
  if (!r) return { hit: false };
  if (!i || (hidden(i) && i.owner_id !== me && !s.matches.some((m) => m.idea_id === i.id && m.builder_id === me && m.status === "signed"))) return err(404, "idea not found");
  const mine = i.owner_id === me;
  if (!r[2] && method === "GET") return ok(detail(i, me));
  if (r[2] === "scores" && !mine) {
    if (method === "DELETE") { delete i.given[me]; return ok({ removed: true }); }
    i.given[me] = { novelty: Number(b.novelty), specificity: Number(b.specificity), feasibility: Number(b.feasibility), note: String(b.note ?? ""), version: i.version, updated_at: iso(Date.now()) };
    return ok({ id: i.id, scores: scores(i) });
  }
  if (r[2] === "report") return mine ? err(400, "you cannot report your own idea") : ok({ report_id: "rep_idea" });
  if (r[2] === "interest") {
    if (mine) return err(400, "you cannot match with your own idea");
    let m = s.matches.find((x) => x.idea_id === i.id && x.builder_id === me && live(x));
    if (m && m.status !== "invited") return err(409, "you already have a match on this idea");
    if (m) { m.pitch = String(b.pitch); m.status = "accepted"; } else {
      m = { ...newMatch(`match_${++s.n}`, i, me, "proposed", String(b.pitch)), movesAt: Date.now() + PARTNER_MS };
      s.matches.unshift(m);
    }
    return ok(out(m, me));
  }
  if (!mine) return err(404, "idea not found");
  switch (r[2]) {
    case undefined: {
      const next = { title: b.title ?? i.title, teaser: b.teaser ?? i.teaser, fields: b.fields ?? i.fields };
      const reworded = JSON.stringify(next) !== JSON.stringify({ title: i.title, teaser: i.teaser, fields: i.fields });
      const noted = !!b.terms && ((b.terms as IdeaTerms).note ?? "") !== (i.terms.note ?? "");
      if (i.status === "withdrawn") return err(409, "open the idea again before you change it");
      if (i.status !== "private" && (reworded || noted) && b.acknowledge_disclosure !== true) return err(409, PUBLIC_WARNING);
      if (reworded) { i.version += 1; i.prior_art = null; }
      Object.assign(i, next, b.terms ? { terms: { ...TERMS, ...(b.terms as IdeaTerms) } } : {});
      return ok(detail(i, me));
    }
    case "withdraw": i.status = "withdrawn"; for (const m of s.matches) if (m.idea_id === i.id && live(m) && m.status !== "signed") m.status = "expired"; return ok(card(i));
    case "publish": case "reopen":
      if (r[2] === "publish" && !hidden(i)) return err(409, "the idea is already public");
      if (hidden(i) && b.acknowledge_disclosure !== true) return err(409, PUBLIC_WARNING);
      i.status = "sealed"; return ok(card(i));
    case "scores": return ok({ items: Object.values(i.given).map((x) => scoreOut(i, x)) });
    case "builders": return ok({ items: [{ user_id: "u_kwame", why: "Works on: Python, Extreme events" }, { user_id: "u_sofia", why: "Works on: Microscopy" }].filter((p) => !s.matches.some((m) => m.idea_id === i.id && m.builder_id === p.user_id)) });
    case "invite": { const m = newMatch(`match_${++s.n}`, i, String(b.user_id), "invited", ""); s.matches.unshift(m); return ok(out(m, me)); }
    case "prior-art":
      i.prior_art = { novelty: 0.78, similar: [{ title: "Self-healing field notebooks", source: "agora:idea:idea_1", score: 0.22 }], basis: "title+teaser", checked_at: iso(Date.now()) };
      return ok({ id: i.id, ...i.prior_art, notice: NOTICE });
    default: return { hit: false };
  }
}
