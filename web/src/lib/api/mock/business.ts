/** In-memory mock of /business routes (shapes and main rules match services/agora/modules/business). */
type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const NOT_AVAILABLE = "this member is not taking intro requests for that";

const PLANS = [
  { id: "startup_free", label: "Startup listing", price_minor: 0, currency: "CAD", kinds: ["startup"], seats: 2, open_briefs: 1, contacts_per_month: 0, verified_badge: false,
    summary: "A startup page in the directory and one open brief. Members come to you." },
  { id: "startup_plus", label: "Startup", price_minor: 4900, currency: "CAD", kinds: ["startup"], seats: 5, open_briefs: 5, contacts_per_month: 15, verified_badge: false,
    summary: "Five briefs, five seats, and 15 intro requests a month to members who opted in." },
  { id: "business", label: "Business", price_minor: 34900, currency: "CAD", kinds: ["startup", "business"], seats: 10, open_briefs: 20, contacts_per_month: 75, verified_badge: true,
    summary: "Verified page, 20 briefs, 10 seats, 75 intro requests a month, aggregate brief stats." },
  { id: "partner", label: "Partner", price_minor: null, currency: "CAD", kinds: ["startup", "business"], seats: 50, open_briefs: 100, contacts_per_month: 300, verified_badge: true,
    summary: "From 2,000 CAD a month: sponsored research rooms, private challenges, SSO, invoicing." },
];
const UNPAID = { id: "business_unpaid", label: "Page only (no plan yet)", price_minor: 0, currency: "CAD", kinds: ["business"], seats: 2, open_briefs: 0, contacts_per_month: 0, verified_badge: false, summary: "" };
const CATS = ["hiring", "consulting", "advisory", "beta_testing", "research_partnership", "pilot"];
const NEVER = ["Searching or browsing members", "Member lists, exports or contact details", "Ads targeted with member data",
  "AI profiling of members", "Messages to members who did not opt in"];

function seed() {
  const now = new Date().toISOString();
  return {
    orgs: [
      { id: "org_1", slug: "mycelia-labs", name: "Mycelia Labs", kind: "startup", tagline: "Fungal networks as living sensors.", about: "Three ecologists turning soil fungi into cheap field sensors.",
        website: "https://mycelia.example", location: "Toronto", fields: ["Ecology", "Cell biology"], stage: "seed", team_size: 4, founded_year: 2025, looking_for: ["beta_testing", "advisory"],
        plan: "startup_plus", verified: false, status: "active", cycle: "monthly", renews_at: new Date(Date.now() + 20 * 86400_000).toISOString() },
      { id: "org_2", slug: "northwind-bio", name: "Northwind Bio", kind: "business", tagline: "Protein design for crop resilience.", about: "Mid-size agri-biotech.",
        website: "", location: "Guelph", fields: ["Cell biology", "Mathematics"], stage: "established", team_size: 120, founded_year: 2012, looking_for: ["research_partnership", "hiring"],
        plan: "business", verified: true, status: "active", cycle: "annual", renews_at: null },
    ] as Obj[],
    briefs: [
      { id: "br_1", org_id: "org_1", category: "beta_testing", title: "Try our soil sensor kit for 3 weeks", body: "We ship a kit; you log readings next to your usual probes.",
        fields: ["Ecology"], compensation: "Kit is yours to keep", remote: true, status: "open", created_at: now },
      { id: "br_2", org_id: "org_2", category: "research_partnership", title: "Co-author a drought-stress protein study", body: "Looking for a lab with field trial data.",
        fields: ["Cell biology"], compensation: "Funded, 40,000 CAD", remote: true, status: "open", created_at: now },
    ] as Obj[],
    seats: [
      { id: "seat_1", org_id: "org_1", user_id: "__me__", role: "owner", accepted: true, name: "You" },
      { id: "seat_2", org_id: "org_1", user_id: "u_lin", role: "member", accepted: true, name: "Lin H." },
    ] as Obj[],
    hands: [{ id: "h_1", brief_id: "br_1", org_id: "org_1", note: "I run a moss lab and can test in bogs.", status: "pending", conversation_id: null,
      member: { pen_name: "quiet-heron", badges: ["ORCID-verified"] }, mine: false }] as Obj[],
    intros: [{ id: "in_1", org: "Northwind Bio", slug: "northwind-bio", verified: true, category: "research_partnership", message: "Your drought papers fit our study. Open to a chat?",
      status: "pending", conversation_id: null, open: true }] as Obj[],
    sent: [] as Obj[],
    optin: { categories: ["research_partnership"] as string[], paused: false, muted: [] as { slug: string; name: string }[] },
    requests: [] as Obj[],
    links: {} as Record<string, string>,
    n: 10,
  };
}
let st = seed();
export function resetBusiness(): void { st = seed(); }
/** Tests and demos: an invite link someone else's organisation gave you. */
export function mockInvite(code: string, slug: string): void {
  const o = st.orgs.find((x) => x.slug === slug)!;
  const id = `seat_${++st.n}`;
  st.seats.push({ id, org_id: o.id, user_id: "", role: "member", accepted: false, name: "Unused invite link" });
  st.links[code] = id;
}

const orgOf = (id: string) => st.orgs.find((o) => o.id === id || o.slug === id);
const planOf = (o: Obj) => [...PLANS, UNPAID].find((p) => p.id === o.plan)!;
const mineSeat = (o: Obj, me: string) => st.seats.find((s) => s.org_id === o.id && (s.user_id === me || s.user_id === "__me__") && s.accepted);
const openBriefs = (oid: unknown) => st.briefs.filter((b) => b.org_id === oid && b.status === "open");
const badge = (o: Obj) => Boolean(o.verified) && planOf(o).verified_badge;
const orgView = (o: Obj, me: string) => {
  const { plan: _p, verified: _v, cycle: _c, renews_at: _r, status, ...rest } = o;
  void _p; void _v; void _c; void _r;
  const role = mineSeat(o, me)?.role ?? null;
  return { ...rest, verified: badge(o), plan_label: planOf(o).label, open_briefs: openBriefs(o.id), my_role: role, ...(role ? { status } : {}) };
};
const cleanSite = (v: string) => (!v ? "" : /^https?:\/\/[^\s]+\.[^\s]+$/i.test(v) ? v : /^[^:\s]+\.[^:\s]+$/.test(v) ? `https://${v}` : null);

export function businessMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown> = {}): Res {
  if (!path.startsWith("/business")) return { hit: false };
  const p = path.slice("/business".length);
  const b = (body ?? {}) as Obj;
  let m: RegExpMatchArray | null;
  if (method === "GET" && p === "/plans") return ok({ plans: PLANS.map((x) => ({ ...x, annual_price_minor: x.price_minor === null ? null : x.price_minor * 10 })), categories: CATS,
    stages: ["idea", "pre_seed", "seed", "series_a", "growth", "established"], never_for_sale: NEVER, annual_months_charged: 10, members_pay: 0 });
  if (method === "GET" && p === "/directory") {
    const field = String(query.field ?? "").toLowerCase();
    return ok(st.orgs.filter((o) => o.status === "active" && (!query.kind || o.kind === query.kind) && (!field || (o.fields as string[]).some((f) => f.toLowerCase().includes(field)))
      && (!query.looking_for || (o.looking_for as string[]).includes(String(query.looking_for)))
      && (!query.q || `${o.name} ${o.tagline}`.toLowerCase().includes(String(query.q).toLowerCase())))
      .map((o) => ({ slug: o.slug, name: o.name, kind: o.kind, tagline: o.tagline, fields: o.fields, stage: o.stage, looking_for: o.looking_for, location: o.location,
        verified: badge(o), open_briefs: openBriefs(o.id).length })));
  }
  if (method === "GET" && p === "/briefs") {
    return ok(st.briefs.filter((x) => x.status === "open" && (!query.category || x.category === query.category)).map((x) => {
      const o = orgOf(String(x.org_id))!;
      return { ...x, org: { slug: o.slug, name: o.name, kind: o.kind, verified: badge(o) }, matches_my_fields: true,
        yours: Boolean(mineSeat(o, me)),
        raised: st.hands.some((h) => h.brief_id === x.id && h.mine && h.status !== "withdrawn") };
    }));
  }
  if (method === "GET" && p === "/me") {
    return ok({
      orgs: st.seats.filter((s) => s.user_id === me || s.user_id === "__me__").map((s) => { const o = orgOf(String(s.org_id))!; return { seat_id: s.id, role: s.role, accepted: s.accepted, slug: o.slug, name: o.name, kind: o.kind, plan: o.plan, status: o.status }; }),
      hands: st.hands.filter((h) => h.mine && h.status !== "withdrawn").map((h) => { const o = orgOf(String(h.org_id)); return { id: h.id, brief_id: h.brief_id, brief: st.briefs.find((x) => x.id === h.brief_id)?.title ?? "(removed)", note: h.note, org: o?.name ?? "(removed)", slug: o?.slug ?? null, status: h.status, conversation_id: h.conversation_id }; }),
      intros: st.intros, optin: st.optin,
    });
  }
  if (method === "PUT" && p === "/me/optin") { st.optin = { ...st.optin, categories: (b.categories as string[]) ?? [], paused: Boolean(b.paused) }; return ok(st.optin); }
  if (method === "POST" && p === "/me/stop-all") {
    st.optin = { ...st.optin, categories: [], paused: true };
    st.intros.forEach((i) => { if (i.status === "pending") { i.status = "declined"; i.open = false; } });
    return ok(st.optin);
  }
  if (method === "POST" && p === "/me/muted") {
    const o = orgOf(String(b.slug));
    if (!o) return err(404, "organisation not found");
    const rest = st.optin.muted.filter((x) => x.slug !== o.slug);
    st.optin = { ...st.optin, muted: b.muted ? [...rest, { slug: String(o.slug), name: String(o.name) }] : rest };
    return ok(st.optin);
  }
  if (method === "POST" && (m = p.match(/^\/briefs\/([^/]+)\/hands$/))) {
    const br = st.briefs.find((x) => x.id === m![1] && x.status === "open");
    if (!br) return err(404, "brief not found or closed");
    if (mineSeat(orgOf(String(br.org_id))!, me)) return err(400, "you hold a seat in this organisation");
    if (st.hands.some((h) => h.brief_id === br.id && h.mine && h.status !== "withdrawn")) return err(409, "you already raised your hand on this brief");
    const h = { id: `h_${++st.n}`, brief_id: br.id, org_id: br.org_id, note: b.note ?? "", status: "pending", conversation_id: null, member: { pen_name: "you", badges: [] }, mine: true };
    st.hands.push(h);
    return ok({ id: h.id });
  }
  if (method === "DELETE" && (m = p.match(/^\/hands\/([^/]+)$/))) {
    const h = st.hands.find((x) => x.id === m![1] && x.mine);
    if (!h) return err(404, "not found");
    h.status = "withdrawn";
    return ok(undefined);
  }
  if (method === "POST" && (m = p.match(/^\/(intros|hands)\/([^/]+)\/answer$/))) {
    const row = (m[1] === "intros" ? st.intros : st.hands).find((x) => x.id === m![2]);
    if (!row) return err(404, "not found");
    if (row.status !== "pending") return err(409, "already answered");
    row.status = b.accept ? "accepted" : "declined";
    row.open = false;
    row.conversation_id = b.accept ? "dm:1,2" : null;
    return ok({ id: row.id, status: row.status, conversation_id: row.conversation_id });
  }
  if (method === "POST" && (m = p.match(/^\/seats\/([^/]+)\/answer$/))) {
    const seat = st.seats.find((s) => s.id === m![1]);
    if (!seat) return err(404, "invite not found");
    if (b.accept) seat.accepted = true;
    else st.seats = st.seats.filter((s) => s !== seat);
    return ok({ seat_id: seat.id, accepted: Boolean(b.accept) });
  }
  if (method === "POST" && (m = p.match(/^\/invites\/(peek|redeem)$/))) {
    const seat = st.seats.find((s) => s.id === st.links[String(b.code)]);
    const o = seat && orgOf(String(seat.org_id));
    if (!seat || !o || seat.user_id) return err(404, "this invite link is not valid any more; ask for a new one");
    if (m[1] === "redeem") {
      if (mineSeat(o, me)) return err(409, "you already have a seat or an invite in this organisation");
      Object.assign(seat, { user_id: me, accepted: true, name: "You" });
    }
    return ok({ org: o.name, slug: o.slug, role: seat.role });
  }
  if (method === "POST" && p === "/orgs") {
    const name = String(b.name ?? "").trim();
    if (name.length < 2) return err(400, "give the organisation a name");
    if (st.orgs.some((o) => String(o.name).toLowerCase() === name.toLowerCase())) return err(409, "another organisation already uses that name, or one that looks like it");
    const site = cleanSite(String(b.website ?? ""));
    if (site === null) return err(400, "enter a website address such as https://example.org");
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "org";
    const kind = (b.kind as string) ?? "startup";
    const o = { id: `org_${++st.n}`, slug, name, kind, tagline: b.tagline ?? "", about: b.about ?? "", website: site, location: b.location ?? "", fields: b.fields ?? [],
      stage: b.stage ?? "idea", team_size: b.team_size ?? 1, founded_year: b.founded_year ?? null, looking_for: b.looking_for ?? [], plan: kind === "startup" ? "startup_free" : "business_unpaid",
      verified: false, status: "active", cycle: "", renews_at: null };
    st.orgs.push(o);
    st.seats.push({ id: `seat_${++st.n}`, org_id: o.id, user_id: me, role: "owner", accepted: true, name: "You" });
    return ok(orgView(o, me));
  }
  if (method === "POST" && (m = p.match(/^\/orgs\/([^/]+)\/report$/))) return ok({ status: "reported" });
  if ((m = p.match(/^\/orgs\/([^/]+)$/))) {
    const o = orgOf(m[1]!);
    if (!o) return err(404, "organisation not found");
    if (method === "GET") return o.status === "active" || mineSeat(o, me) ? ok(orgView(o, me)) : err(404, "organisation not found");
    const mine = mineSeat(o, me);
    if (!mine || mine.role === "member") return err(403, "you do not hold a seat with that role in this organisation");
    if (method === "PATCH") {
      const site = b.website === undefined || b.website === null ? undefined : cleanSite(String(b.website));
      if (site === null) return err(400, "enter a website address such as https://example.org");
      if ((b.name && b.name !== o.name) || (site !== undefined && site !== o.website)) o.verified = false;
      for (const [k, v] of Object.entries(b)) if (v !== null && v !== undefined) o[k] = k === "website" ? site : v;
      return ok(orgView(o, me));
    }
    if (method === "DELETE") {
      if (mine.role !== "owner") return err(403, "only the owner can close the organisation");
      st.orgs = st.orgs.filter((x) => x !== o);
      st.seats = st.seats.filter((s) => s.org_id !== o.id);
      st.briefs = st.briefs.filter((x) => x.org_id !== o.id);
      st.hands = st.hands.filter((x) => x.org_id !== o.id);
      return ok(undefined);
    }
  }
  if ((m = p.match(/^\/orgs\/([^/]+)\/(seats|invite-links|transfer|briefs|hands|intros|usage|plan-requests)(?:\/([^/]+))?$/))) {
    const o = orgOf(m[1]!);
    if (!o) return err(404, "organisation not found");
    const mine = mineSeat(o, me);
    if (!mine) return err(403, "you do not hold a seat with that role in this organisation");
    const plan = planOf(o);
    const seats = st.seats.filter((s) => s.org_id === o.id);
    const [, , what, id] = m;
    if (what === "seats") {
      if (method === "GET") return ok(seats.map((s) => ({ seat_id: s.id, role: s.role, accepted: s.accepted, you: s === mine, link: !s.user_id, name: s.name })));
      const seat = seats.find((s) => s.id === id);
      if (!seat) return err(404, "seat not found");
      if (method === "PATCH") { seat.role = b.role; return ok({ seat_id: seat.id, role: seat.role }); }
      if (seat.role === "owner") return err(400, "transfer ownership first");
      st.seats = st.seats.filter((s) => s !== seat);
      return ok(undefined);
    }
    if (what === "invite-links") {
      if (seats.length >= plan.seats) return err(409, "seat limit for this plan reached");
      const seat = { id: `seat_${++st.n}`, org_id: o.id, user_id: "", role: b.role, accepted: false, name: "Unused invite link" };
      st.seats.push(seat);
      const code = `mock-invite-${st.n}-abcdefghij`;
      st.links[code] = seat.id;
      return ok({ seat_id: seat.id, role: seat.role, code, expires_days: 14 });
    }
    if (what === "transfer") {
      const seat = seats.find((s) => s.id === b.seat_id && s.accepted && s !== mine);
      if (mine.role !== "owner" || !seat) return err(400, "choose a teammate who has accepted their seat");
      seat.role = "owner";
      mine.role = "admin";
      return ok({ ok: true });
    }
    if (what === "briefs") {
      if (method === "GET") return ok(st.briefs.filter((x) => x.org_id === o.id).map((x) => ({ ...x, pending_hands: st.hands.filter((h) => h.brief_id === x.id && h.status === "pending").length, on_hold: false })).reverse());
      if (plan.open_briefs === 0) return err(409, "this organisation needs a plan before it can post briefs");
      if (openBriefs(o.id).length >= plan.open_briefs) return err(409, "open brief limit for this plan reached; close one or change plan");
      const x = { id: `br_${++st.n}`, org_id: o.id, fields: [], compensation: "", remote: true, ...b, status: "open", created_at: new Date().toISOString() };
      st.briefs.push(x);
      return ok(x);
    }
    if (what === "hands") return ok(st.hands.filter((h) => h.org_id === o.id && !h.mine).map((h) => ({ ...h, brief: st.briefs.find((x) => x.id === h.brief_id)?.title ?? "(removed)" })));
    if (what === "intros") {
      if (method === "GET") return ok(st.sent.filter((x) => x.org_id === o.id));
      if (plan.contacts_per_month === 0) return err(403, "intro requests need a paid plan; members can still raise their hand on your briefs");
      // the mock member "u_private" stands for anyone who did not opt in
      if (b.user_id === "u_private") return err(403, NOT_AVAILABLE);
      const hand = st.hands.find((h) => h.id === b.hand_id);
      const row = { id: `sent_${++st.n}`, org_id: o.id, category: b.category, message: b.message, status: "sent", to: hand ? (hand.member as Obj).pen_name : null, conversation_id: null, created_at: new Date().toISOString() };
      st.sent.unshift(row);
      return ok({ id: row.id, status: "pending" });
    }
    if (what === "usage") {
      const req = st.requests.find((r) => r.org_id === o.id);
      return ok({ plan: o.plan, label: plan.label, intros_used: st.sent.filter((x) => x.org_id === o.id).length, intros_quota: plan.contacts_per_month,
        open_briefs: openBriefs(o.id).length, open_briefs_quota: plan.open_briefs, seats_quota: plan.seats, cycle: o.cycle, renews_at: o.renews_at, pending_request: req ?? null });
    }
    if (what === "plan-requests") {
      if (mine.role === "member") return err(403, "you do not hold a seat with that role in this organisation");
      const had = st.requests.some((r) => r.org_id === o.id);
      st.requests = st.requests.filter((r) => r.org_id !== o.id);
      if (method === "DELETE") return had ? ok(undefined) : err(404, "there is no pending plan request");
      st.requests.push({ id: `pr_${++st.n}`, org_id: o.id, plan: b.plan, cycle: b.cycle, status: "pending", created_at: new Date().toISOString() });
      return ok({ id: `pr_${st.n}`, status: "pending", note: "Staff confirm plan changes after billing is set up." });
    }
  }
  if ((m = p.match(/^\/briefs\/([^/]+)(?:\/(close|reopen))?$/))) {
    const br = st.briefs.find((x) => x.id === m![1]);
    const o = br && orgOf(String(br.org_id));
    if (!br || !o || !mineSeat(o, me)) return err(404, "brief not found");
    if (method === "DELETE") { st.briefs = st.briefs.filter((x) => x !== br); return ok(undefined); }
    if (m[2] === "reopen" && openBriefs(o.id).length >= planOf(o).open_briefs) return err(409, "open brief limit for this plan reached; close one or change plan");
    if (m[2]) br.status = m[2] === "close" ? "closed" : "open";
    else for (const [k, v] of Object.entries(b)) if (v !== null && v !== undefined) br[k] = v;
    return ok(br);
  }
  return err(404, `mock: no route ${method} /business${p}`);
}
