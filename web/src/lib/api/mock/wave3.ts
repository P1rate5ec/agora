/** In-memory mock of the Tickles routes (shapes match the backend routers). */
type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const ok = (out: unknown): Res => ({ hit: true, out });

const DAY = 86_400_000;
function seed() {
  const now = Date.now();
  return {
    tickles: [{ id: "tk_1", group_id: "g_bayes", title: "Could we mine asteroids by 2060?", premise: "A thought experiment.", kind: "scifi_real", visibility: "private",
      status: "open", created_by: "u_ada", created_at: new Date(now).toISOString(), is_member: true, ratings: [70] as number[] }] as (Obj & { ratings: number[] })[],
    canon: [{ id: "c_1", position: 1, text: "A robotic probe returns 1 kg of ore.", author_id: "u_ada", by_agent: false, proposal_id: null, parent_canon_id: null, status: "accepted", created_at: new Date(now).toISOString() }] as Obj[],
    proposals: [{ id: "pp_1", tickle_id: "tk_1", proposer_id: "u_grace", by_agent: false, text: "Ore refining happens in orbit.", parent_canon_id: null, status: "open", close_reason: null,
      yes: 1, no: 0, threshold: 2, member_count: 3, my_vote: null as string | null, canon_id: null, created_at: new Date(now).toISOString(), expires_at: new Date(now + 14 * DAY).toISOString(), closed_at: null }] as Obj[],
  };
}
let st = seed();
export function resetWave3(): void {
  st = seed();
}

const meter = (t: { ratings: number[] }) => {
  const r = [...t.ratings].sort((a, b) => a - b);
  return { median: r.length ? r[Math.floor((r.length - 1) / 2)]! : null, count: r.length };
};
const tickleView = (t: Obj & { ratings: number[] }, full: boolean) => {
  const { ratings: _r, ...rest } = t;
  void _r;
  return full ? { ...rest, canon: st.canon, threshold: 2, member_count: 3, reality_meter: meter(t) } : rest;
};

export function wave3Mock(method: string, path: string, body: unknown, me: string): Res {
  const b = (body ?? {}) as Obj;
  if (path.startsWith("/tickles")) {
    if (method === "GET" && path === "/tickles") return ok({ items: st.tickles.map((t) => tickleView(t, false)) });
    if (method === "POST" && path === "/tickles") {
      const t = { id: `tk_${Date.now()}`, group_id: String(b.group_id), title: String(b.title), premise: String(b.premise ?? ""), kind: String(b.kind), visibility: String(b.visibility),
        status: "open", created_by: me, created_at: new Date().toISOString(), is_member: true, ratings: [] as number[] };
      st.tickles.unshift(t);
      return { hit: true, out: tickleView(t, true) };
    }
    let m = /^\/tickles\/proposals\/([^/]+)\/vote$/.exec(path);
    if (m && method === "POST") {
      const p = st.proposals.find((x) => x.id === m![1]);
      if (!p) return err(404, "proposal not found");
      if (p.status !== "open") return err(409, "proposal is closed");
      const prev = p.my_vote as string | null;
      if (prev) p[prev as "yes" | "no"] = Number(p[prev as "yes" | "no"]) - 1;
      p.my_vote = String(b.vote);
      p[p.my_vote as "yes" | "no"] = Number(p[p.my_vote as "yes" | "no"]) + 1;
      if (Number(p.yes) >= Number(p.threshold)) {
        p.status = "accepted";
        st.canon.push({ id: `c_${Date.now()}`, position: st.canon.length + 1, text: String(p.text), author_id: String(p.proposer_id), by_agent: false, proposal_id: String(p.id), parent_canon_id: null, status: "accepted", created_at: new Date().toISOString() });
      }
      return ok(p);
    }
    m = /^\/tickles\/([^/]+)(?:\/(proposals|reality))?$/.exec(path);
    if (!m) return { hit: false };
    const t = st.tickles.find((x) => x.id === m![1]);
    if (!t) return err(404, "tickle not found");
    if (method === "GET" && !m[2]) return { hit: true, out: tickleView(t, true) };
    if (m[2] === "proposals" && method === "GET") return ok({ items: st.proposals.filter((p) => p.tickle_id === t.id) });
    if (m[2] === "proposals" && method === "POST") {
      const p = { id: `pp_${Date.now()}`, tickle_id: t.id, proposer_id: me, by_agent: false, text: String(b.text), parent_canon_id: (b.parent_canon_id as string) ?? null, status: "open", close_reason: null,
        yes: 0, no: 0, threshold: 2, member_count: 3, my_vote: null, canon_id: null, created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 14 * DAY).toISOString(), closed_at: null };
      st.proposals.push(p);
      return ok(p);
    }
    if (m[2] === "reality" && method === "POST") {
      if (t.kind !== "scifi_real") return err(400, "reality meter is only for sci-fi-real tickles");
      t.ratings = [Number(b.score)];
      return ok({ tickle_id: t.id, reality_meter: meter(t) });
    }
    return { hit: false };
  }
  return { hit: false };
}
