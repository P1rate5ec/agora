/** In-memory mock of the Idea Market routes (shapes match the backend routers). */
type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const NOTICE = "Ideas alone are generally not legally protectable. This is not legal advice.";
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const ok = (out: unknown): Res => ({ hit: true, out });

function seed() {
  const now = Date.now();
  return {
    ideas: [{ id: "idea_1", title: "Self-healing field notebooks", teaser: "Paper that logs corrections as you write.", fields: ["Ecology"], scores: { count: 0 }, prior_art: null, status: "sealed",
      terms: { revenue_share_pct: 5, years: 5, credit: true }, owner_id: "u_grace", seal_id: "local-sha256:abc", sha256: "abc", created_at: new Date(now).toISOString() }] as Obj[],
    matches: [] as Obj[],
  };
}
let st = seed();
export function resetWave3(): void {
  st = seed();
}

const matchOut = (m: Obj, me: string) => ({ ...m, role: m.owner_id === me ? "owner" : "builder", notice: NOTICE });

export function wave3Mock(method: string, path: string, body: unknown, me: string): Res {
  const b = (body ?? {}) as Obj;
  if (!path.startsWith("/ideamarket/")) return { hit: false };
  if (method === "GET" && path === "/ideamarket/ideas") return ok({ items: st.ideas, notice: NOTICE, matching_enabled: true });
  if (method === "POST" && path === "/ideamarket/ideas") {
    const i = { id: `idea_${Date.now()}`, title: String(b.title), teaser: String(b.teaser), fields: (b.fields as string[]) ?? [], scores: { count: 0 }, prior_art: null, status: "sealed",
      terms: (b.terms as Obj) ?? { revenue_share_pct: 5, years: 5, credit: true }, owner_id: me, seal_id: "local-sha256:new", sha256: "new", created_at: new Date().toISOString() };
    st.ideas.unshift(i);
    return ok({ ...i, full_text: String(b.full_text), full_text_visible: true, notice: NOTICE, matching_enabled: true });
  }
  if (method === "GET" && path === "/ideamarket/matches") return ok({ items: st.matches.map((x) => matchOut(x, me)) });
  let m = /^\/ideamarket\/matches\/([^/]+)(?:\/(accept|decline|sign|deal|overlap))?$/.exec(path);
  if (m) {
    const x = st.matches.find((y) => y.id === m![1]);
    if (!x) return err(404, "match not found");
    if (method === "GET" && !m[2]) return ok(matchOut(x, me));
    if (method !== "POST") return { hit: false };
    if (m[2] === "accept" || m[2] === "decline") { x.status = m[2] === "accept" ? "accepted" : "declined"; return ok(matchOut(x, me)); }
    if (m[2] === "sign") {
      if (x.status !== "accepted") return err(409, "match must be accepted first");
      x[x.owner_id === me ? "owner_signed" : "builder_signed"] = true;
      if (x.owner_signed && x.builder_signed) x.status = "signed";
      return ok(matchOut(x, me));
    }
    if (m[2] === "overlap") {
      if (x.builder_id !== me) return err(403, "only the builder can submit existing work for the overlap check");
      if (x.status !== "signed") return err(409, "the overlap check runs only after both sides have signed the Idea Agreement");
      if (x.overlap_check === "done") return err(409, "the overlap check has already run for this match");
      if (!String(b.existing_work ?? "").trim()) return err(422, "existing_work is required");
      x.overlap_check = "done";
      x.overlap = { summary: "Mock check: little overlap with the sealed idea." };
      return ok(matchOut(x, me));
    }
    if (m[2] === "deal") {
      if (!(Number(b.amount_minor) > 0)) return err(422, "amount_minor is required");
      if (x.status !== "signed") return err(409, "both parties must sign first");
      x.deal_id = x.deal_id ?? "deal_1";
      return ok(matchOut(x, me));
    }
    return { hit: false };
  }
  m = /^\/ideamarket\/ideas\/([^/]+)(?:\/(withdraw|prior-art|scores|interest))?$/.exec(path);
  if (!m) return { hit: false };
  const i = st.ideas.find((y) => y.id === m![1]);
  if (!i) return err(404, "idea not found");
  const own = i.owner_id === me;
  if (method === "GET" && !m[2]) return ok({ ...i, full_text: own ? "Full sealed text of the idea." : null, full_text_visible: own, notice: NOTICE, matching_enabled: true });
  if (method !== "POST") return { hit: false };
  if (m[2] === "withdraw") { if (!own) return err(403, "owner only"); i.status = "withdrawn"; return ok(i); }
  if (m[2] === "prior-art") {
    if (!own) return err(403, "owner only");
    i.prior_art = { novelty: 0.8, similar: [{ title: "Smart notebooks", source: "agora", score: 0.2 }], basis: "Local similarity against other teasers.", checked_at: new Date().toISOString() };
    return ok({ id: i.id, ...(i.prior_art as Obj), notice: NOTICE });
  }
  if (m[2] === "scores") {
    if (own) return err(403, "owners cannot score their own idea");
    const v = (k: string) => Number(b[k]);
    i.scores = { count: 1, novelty: v("novelty"), specificity: v("specificity"), feasibility: v("feasibility"), overall: Math.round(((v("novelty") + v("specificity") + v("feasibility")) / 3) * 10) / 10 };
    return ok({ id: i.id, scores: i.scores });
  }
  if (m[2] === "interest") {
    if (own) return err(403, "owners cannot express interest in their own idea");
    if (st.matches.some((x) => x.idea_id === i.id && x.builder_id === me && ["proposed", "accepted"].includes(String(x.status)))) return err(409, "you already have an open match");
    const x = { id: `match_${Date.now()}`, status: "proposed", idea_id: i.id, idea: i, owner_id: i.owner_id, builder_id: me, pitch: String(b.pitch), terms: i.terms, agreement: "IDEA AGREEMENT (template, not lawyer-reviewed)",
      agreement_sha256: "def", overlap_check: "skipped", overlap: null, owner_signed: false, builder_signed: false, can_read_full_text: false, deal_id: null, created_at: new Date().toISOString() };
    st.matches.push(x);
    return ok(matchOut(x, me));
  }
  return { hit: false };
}
