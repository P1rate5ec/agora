/** In-memory mock of /v1/missingpiece (requests, opportunities, replications), following the module's rules: only the
 * author sees who offered, a withdrawn offer is final, one report per person, no paid offers. */
type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah" };
const GROUPS: Record<string, string> = { g_bayes: "Bayesian Methods Reading Group", g_plankton: "Plankton Modelling" };
const HOUR = 3_600_000;
const ago = (h: number) => new Date(Date.now() - h * HOUR).toISOString();
const day = (d: number) => new Date(Date.now() + d * 24 * HOUR).toISOString().slice(0, 10);

type Req = Obj & { id: string; author_id: string; status: string; visibility: string; helpers: Obj[]; my_status?: string | null };
type Opp = Obj & { id: string; poster_id: string; status: string };
type Rep = Obj & { id: string; owner_id: string; status: string; results: Obj[] };
const req = (o: Obj): Req => ({ description: "", skills: [], field: "", offers: [], visibility: "targeted", status: "open", group_id: null, group_name: null,
  helper_id: null, helper_name: null, outcome: null, resolution_note: "", closed_at: null, helpers: [], asked: 0, declined: 0, ...o }) as unknown as Req;

function seed() {
  return {
    n: 0,
    pings: true,
    requests: [
      req({ id: "mp_mine", author_id: "u_ada", title: "Our bloom model diverges when the time step changes", field: "Ecology", created_at: ago(30), asked: 5, declined: 1,
        description: "An agent-based plankton model gives different bloom dates at dt = 1 h and dt = 10 min. We think it is the way we apply noise, but nobody here has done stochastic integration.",
        skills: ["Stochastic PDEs", "Julia"], offers: ["coauthorship"], group_id: "g_plankton", group_name: GROUPS.g_plankton,
        helpers: [
          { user_id: "u_lin", display_name: NAMES.u_lin, note: "You probably need to scale the noise with the square root of dt. Happy to look at the code.", why: "Shares your need for: Stochastic PDEs, Julia", source: "match", referred_by_name: null, responded_at: ago(4), connection: "none" },
          { user_id: "u_kwame", display_name: NAMES.u_kwame, note: "", why: "Suggested by someone who was asked first", source: "referral", referred_by_name: NAMES.u_sofia, responded_at: ago(2), connection: "connected" },
        ] }),
      req({ id: "mp_done", author_id: "u_ada", title: "Which prior for a zero-inflated count?", field: "Statistics", created_at: ago(24 * 20), status: "resolved", skills: ["Bayesian inference"],
        asked: 5, declined: 2, helper_id: "u_lin", helper_name: NAMES.u_lin, outcome: "solved", resolution_note: "A hurdle model with a half-normal prior.", closed_at: ago(24 * 16) }),
      req({ id: "mp_1", author_id: "u_sofia", title: "Mixed-effects model with crossed random effects will not converge", field: "Cell biology", created_at: ago(5),
        description: "Sparse single-cell counts, 12 donors crossed with 8 plates. lme4 gives singular fits.\nI need someone to tell me whether the model or the design is the problem.",
        skills: ["Bayesian inference", "R"], offers: ["acknowledgement", "skill_swap"], my_status: "pinged", why: "Your profile mentions: Bayesian inference", my_note: "", source: "match", asked_at: ago(4) }),
      req({ id: "mp_board", author_id: "u_kwame", title: "Looking for hourly buoy data from the Gulf of Guinea", field: "Climate science", created_at: ago(50), visibility: "board",
        description: "Any year between 2010 and 2020. I can share a cleaned version back.", skills: ["Oceanography", "Data curation"], offers: ["acknowledgement"], my_status: null }),
    ] as Req[],
    opportunities: [
      { id: "op_1", poster_id: "u_lin", kind: "grant", title: "Open Science Seed Fund", description: "Small teams from at least two fields. Up to 30,000 for a year of shared data work.", fields: ["Ecology", "Statistics"], deadline: day(40), url: "https://example.org/call", status: "open", created_at: ago(20) },
      { id: "op_2", poster_id: "u_ada", kind: "conference", title: "Workshop on ocean model uncertainty", description: "", fields: ["Oceanography"], deadline: day(12), url: "", status: "open", created_at: ago(70) },
    ] as Opp[],
    invites: [{ invite_id: "ti_1", opportunity_title: "Early-career exchange on extreme events", opportunity_kind: "grant", deadline: day(25), url: "https://example.org/exchange",
      group_id: "g_new", inviter_id: "u_kwame", inviter_name: NAMES.u_kwame, status: "invited", created_at: ago(8) }] as Obj[],
    teams: [] as Obj[],
    // Private asks: op_2 was asked about before (one yes); others start empty. `asksIn`: what I was asked.
    asks: { op_2: { asked: 5, next_ask_at: ago(-50), yes: ["u_kwame"] } } as Record<string, { asked: number; next_ask_at: string; yes: string[] }>,
    asksIn: [{ ask_id: "ta_1", asker_id: "u_sofia", asker_name: NAMES.u_sofia, why: "Shares your methods", status: "asked", created_at: ago(6),
      opportunity: { id: "op_9", kind: "grant", title: "Cross-field pilot grant", description: "For two or three people from different fields who have not worked together before.", fields: ["Statistics"], deadline: day(30), url: "" } }] as Obj[],
    replications: [
      { id: "rc_1", owner_id: "u_sofia", subject_kind: "paper", subject_id: "10.5555/agora.0142", title: "Soil fungi move nitrogen between unrelated plants", status: "open", required_agreeing: 2, created_at: ago(90),
        description: "Figure 2 only: the 15N transfer after 21 days. The protocol and raw counts are linked.", code_url: "https://example.org/code", data_url: "https://example.org/data",
        results: [{ id: "rr_1", user_id: "u_lin", display_name: NAMES.u_lin, outcome: "partially", report: "Same direction, about half the size of the effect. Our soil was drier.", artifact_hashes: ["9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"], owner_response: "", independent: true, created_at: ago(30) }] },
      { id: "rc_mine", owner_id: "u_ada", subject_kind: "paper", subject_id: "10.5555/agora.0001", title: "Warming moves blooms eleven days earlier", status: "open", required_agreeing: 2, created_at: ago(200),
        description: "", code_url: "", data_url: "",
        results: [{ id: "rr_2", user_id: "u_kwame", display_name: NAMES.u_kwame, outcome: "replicated", report: "Ten days in the reanalysis data, same method.", artifact_hashes: [], owner_response: "", independent: true, created_at: ago(12) }] },
    ] as Rep[],
  };
}
let st = seed();
export function resetMissingpiece(): void { st = seed(); }

const authorView = (r: Req) => {
  const { helpers, ...rest } = r;
  return { ...rest, mine: true, author_name: NAMES[r.author_id], helping: helpers.length };
};
const readerView = (r: Req) => {
  const { helpers: _h, group_id: _g, helper_id: _i, helper_name: _n, outcome: _o, resolution_note: _t, closed_at: _c, asked: _a, declined: _d, ...rest } = r;
  void [_h, _g, _i, _n, _o, _t, _c, _a, _d];
  return { ...rest, mine: false, author_name: NAMES[r.author_id], my_status: r.my_status ?? null };
};
const settings = () => ({ pings_enabled: st.pings, weekly_limit: 3, asked_this_week: 1, paid_available: false });
const oppView = (o: Opp, me: string) => ({ ...o, poster_name: NAMES[o.poster_id], mine: o.poster_id === me, open: o.status === "open" });
const agreeing = (r: Rep) => r.results.filter((x) => x.independent && x.outcome === "replicated").length;
const repView = (r: Rep, me: string, full: boolean) => ({ ...r, results: full ? r.results : r.results.length, owner_name: NAMES[r.owner_id], mine: r.owner_id === me,
  agreeing: agreeing(r), badges: agreeing(r) >= Number(r.required_agreeing) ? ["reproducible"] : [], reported_by_me: r.results.some((x) => x.user_id === me) });

export function missingpieceMock(method: string, path: string, body: unknown, me: string, query: Obj = {}): Res {
  if (!path.startsWith("/missingpiece/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const parts = path.split("/").slice(2).map(decodeURIComponent);
  const page = (rows: unknown[]) => ok(rows.slice(Number(query.offset ?? 0), Number(query.offset ?? 0) + Number(query.limit ?? 50)));
  if (parts[0] === "requests" || parts[0] === "inbox" || parts[0] === "board" || parts[0] === "settings") return requestsMock(method, parts, b, me, page);
  if (parts[0] === "replications") return replicationsMock(method, parts, b, me, query, page);
  return teamsMock(method, parts, b, me, page);
}

type Page = (rows: unknown[]) => Res;
function requestsMock(method: string, [area, id, action, uid, sub]: string[], b: Obj, me: string, page: Page): Res {
  if (area === "settings") {
    if (method === "PUT") st.pings = Boolean(b.pings_enabled);
    return ok(settings());
  }
  if (area === "inbox") return page(st.requests.filter((r) => r.author_id !== me && r.my_status && (r.status === "open" || r.my_status === "helping")).map(readerView));
  if (area === "board") return page(st.requests.filter((r) => r.visibility === "board" && r.status === "open").map((r) => ({ ...readerView(r), mine: r.author_id === me })));
  if (id === "mine") return page(st.requests.filter((r) => r.author_id === me).map(authorView));
  if (!id) {
    if (st.requests.some((r) => r.author_id === me && r.status === "open" && r.title === b.title)) return err(409, "you already have an open request with this title");
    const r = req({ ...b, id: `mp_new${++st.n}`, author_id: me, created_at: ago(0), asked: b.visibility === "board" ? 0 : 5, group_name: GROUPS[String(b.group_id)] ?? null });
    st.requests = [r, ...st.requests];
    return ok(authorView(r));
  }
  const r = st.requests.find((x) => x.id === id);
  if (!r) return err(404, "request not found");
  const own = r.author_id === me;
  if (!action) return ok(own ? authorView(r) : readerView(r));
  if (action === "respond") {
    if (own) return err(404, "request not found");
    if (b.response === "help" && r.my_status === "withdrawn") return err(409, "you withdrew your offer");
    r.my_status = b.response === "help" ? "helping" : r.my_status === "helping" ? "withdrawn" : "declined";
    r.my_note = b.response === "help" ? b.note ?? "" : "";
    return ok({ status: r.my_status });
  }
  if (action === "refer") {
    if (r.author_id === b.user_id) return err(400, "that person cannot be asked right now");
    if (r.my_status === "pinged") r.my_status = "referred";
    return ok({ status: "pinged" });
  }
  if (!own) return err(404, "request not found");
  if (action === "close") {
    if (r.status !== "open") return err(409, "request already closed");
    const good = b.outcome === "solved" || b.outcome === "partly" || (b.helper_id && b.outcome !== "not_solved");
    Object.assign(r, { status: good ? "resolved" : "closed", outcome: b.outcome ?? null, helper_id: b.helper_id ?? null, helper_name: NAMES[String(b.helper_id)] ?? null,
      resolution_note: b.note ?? "", closed_at: ago(0) });
    return ok({ status: r.status });
  }
  if (!uid) return page(r.helpers);
  const h = r.helpers.find((x) => x.user_id === uid);
  if (!h) return err(400, "that person has not offered to help");
  if (sub === "invite") return ok({ group_id: b.group_id, user_id: uid, status: "invited" });
  if (method === "GET") return ok({ to_user_id: uid, context: "missingpiece", request_id: r.id, message: `Thank you for offering to help with “${String(r.title)}”. Can we talk?` });
  h.connection = "pending";
  return ok({ connect_request_id: "r_new", to_user_id: uid });
}

function asksView(o: Opp): Obj {
  const a = st.asks[o.id];
  const team = st.teams.find((t) => t.opportunity_id === o.id);
  const invited = (team?.people ?? []) as Obj[];
  return { opportunity_id: o.id, asked: a?.asked ?? 0, can_ask: !a, next_ask_at: a?.next_ask_at ?? null, team: team ? { group_id: team.group_id, name: team.name } : null,
    interested: (a?.yes ?? []).map((u) => ({ user_id: u, display_name: NAMES[u], why: "Works on something close to this", invited: invited.some((p) => p.user_id === u) })) };
}

function teamsMock(method: string, [area, id, action]: string[], b: Obj, me: string, page: Page): Res {
  if (area === "teams") return ok(st.teams);
  if (area === "team-invites") {
    if (!id) return ok(st.invites.filter((i) => i.status === "invited"));
    const inv = st.invites.find((i) => i.invite_id === id);
    if (!inv) return err(404, "invite not found");
    inv.status = b.accept ? "accepted" : "declined";
    return ok({ status: inv.status, group_id: b.accept ? "g_plankton" : null });
  }
  if (area === "team-asks") {
    if (id === "sent") return ok(st.opportunities.filter((x) => st.asks[x.id]).map((x) => ({ ...asksView(x), opportunity: oppView(x, me) })));
    if (!id) return ok(st.asksIn.filter((a) => a.status !== "declined"));
    const a = st.asksIn.find((x) => x.ask_id === id);
    if (!a) return err(404, "not found");
    a.status = b.interested ? "interested" : "declined";
    return ok({ status: a.status });
  }
  if (area !== "opportunities") return { hit: false };
  if (id === "mine") return page(st.opportunities.filter((o) => o.poster_id === me).map((o) => oppView(o, me)));
  if (!id && method === "GET") return page(st.opportunities.filter((o) => o.status === "open").map((o) => oppView(o, me)));
  if (!id) {
    const o = { ...b, id: `op_new${++st.n}`, poster_id: me, status: "open", created_at: ago(0) } as Opp;
    st.opportunities = [o, ...st.opportunities];
    return ok(oppView(o, me));
  }
  const o = st.opportunities.find((x) => x.id === id);
  if (!o) return err(404, "opportunity not found");
  if (action === "matches") return ok([
    { user_id: "u_lin", display_name: NAMES.u_lin, score: 0.71, why: "Their profile mentions: Stochastic PDEs" },
    { user_id: "u_sofia", display_name: NAMES.u_sofia, score: 0.55, why: "Works on something close to this" },
  ].filter((m) => m.user_id !== o.poster_id));
  if (action === "ask") {
    if (method === "POST") {
      if (st.asks[o.id]) return err(409, "give the people you asked three days to answer first");
      st.asks[o.id] = { asked: 5, next_ask_at: ago(-72), yes: [] };
    }
    return ok(asksView(o));
  }
  if (action === "team") {
    const ids = (b.user_ids ?? []) as string[];
    if (!ids.length) return err(400, "select 1 to 8 people");
    const mine = b.group_id ? st.teams.find((t) => t.group_id === b.group_id) : undefined;
    if (mine) {
      mine.people = [...(mine.people as Obj[]), ...ids.map((u) => ({ user_id: u, display_name: NAMES[u] ?? "A member", status: "invited" }))];
      return ok({ group_id: mine.group_id, invite_ids: ids.map((u) => `ti_${u}`) });
    }
    st.teams = [{ group_id: "g_plankton", opportunity_id: o.id, name: String(b.name || `Team: ${String(o.title)}`), opportunity_title: o.title, created_at: ago(0),
      people: ids.map((u) => ({ user_id: u, display_name: NAMES[u] ?? "A member", status: "invited" })) }, ...st.teams];
    return ok({ group_id: "g_plankton", invite_ids: ids.map((u) => `ti_${u}`) });
  }
  if (o.poster_id !== me) return err(404, "opportunity not found");
  o.status = "closed";
  return ok({ status: "closed" });
}

function replicationsMock(method: string, [, id, action, third]: string[], b: Obj, me: string, query: Obj, page: Page): Res {
  if (id === "results") {
    const hit = st.replications.flatMap((r) => r.results).find((x) => x.id === action);
    if (!hit || third !== "respond") return err(404, "result not found");
    hit.owner_response = b.response;
    return ok({ id: hit.id });
  }
  if (!id && method === "GET") {
    const mine = query.mine === true || query.mine === "true";
    return page(st.replications.filter((r) => (mine ? r.owner_id === me || r.results.some((x) => x.user_id === me) : r.status === "open")).map((r) => repView(r, me, false)));
  }
  if (!id) {
    const r = { ...b, id: `rc_new${++st.n}`, owner_id: me, status: "open", created_at: ago(0), results: [] } as unknown as Rep;
    st.replications = [r, ...st.replications];
    return ok(repView(r, me, false));
  }
  const r = st.replications.find((x) => x.id === id);
  if (!r) return err(404, "challenge not found");
  if (action === "results") {
    if (r.owner_id === me) return err(403, "authors cannot replicate their own work");
    if (r.results.some((x) => x.user_id === me)) return err(409, "you already submitted a result");
    r.results = [...r.results, { ...b, id: `rr_new${++st.n}`, user_id: me, display_name: NAMES[me] ?? "You", owner_response: "", independent: true, created_at: ago(0) }];
    return ok({ id: r.results.at(-1)!.id });
  }
  if (action === "close") r.status = "closed";
  return ok(repView(r, me, true));
}
