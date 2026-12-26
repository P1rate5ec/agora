/** Mock of services/agora/modules/outsideear (one seeded conversation on each side, one offer, one staff report). */
type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const day = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);

const FRAMING = "This is personal advice from a fellow researcher, not legal, medical, HR or union counsel. Advisers are volunteers with no detectable ties to the people you named, but they are not professionals and cannot act for you. Avoid names and details that would identify anyone.";
const CRISIS = "If you are in danger or thinking about harming yourself, contact your local emergency services now. A fellow researcher here cannot act for you in an emergency.";
const RESOURCES = {
  framing: FRAMING, crisis: CRISIS,
  topics: ["Authorship and credit", "Conflict with a supervisor", "Bullying or harassment", "Data or research misconduct", "Changing or leaving a lab", "Contract, visa or funding", "Workload and wellbeing", "Career decisions", "Something else"],
  checked: ["You and the adviser were never in the same Agora group", "You have no shared publication in the works you both imported"],
  not_checked: ["Friendships, shared conferences, committees or grants", "Colleagues who signed up with a personal email address"],
  readers_at_once: 3, readers_max: 9, offer_days: 3, search_days: 10, conversation_days: 30, erased_after_days: 7,
};
const face = (pid: string, role: string, pen_name: string, x: Obj = {}) => ({ pid, role, pen_name, badges: [], ...x });
const ADVISER = { badges: ["Faculty, ecology"], verified: true, basis: "Career checked by Agora staff" };
const seed = () => ({
  requests: [{ id: "er_1", topics: "Authorship and credit", situation: "I did most of the analysis for a paper and have been moved from first to third author without a talk about it.", status: "matched",
    conversation_id: "ec_1", asked_on: day(-4), search_until: null, erased_on: null, can_ask_again: false, shows_pen_name: false }] as Obj[],
  conversations: [
    { id: "ec_1", you: face("p_me", "requester", "Blue Cedar 42"), counterpart: face("p_a", "adviser", "Quiet Heron", ADVISER), topics: "Authorship and credit",
      situation: "I did most of the analysis for a paper and have been moved from first to third author without a talk about it.", status: "open", ends_on: day(27), erased_on: null, thanks: null,
      messages: [{ id: "em_1", author: "p_a", role: "adviser", body: "That sounds hard. Is there anything in writing about who would be first author?", sent_on: day(-1) },
        { id: "em_2", author: "p_me", role: "requester", body: "Only a message from the start of the project.", sent_on: day(0) }] },
    { id: "ec_2", you: face("p_me2", "adviser", "Grey Owl", ADVISER), counterpart: face("p_b", "requester", "Copper Lantern 18"), topics: "Changing or leaving a lab",
      situation: "I want to leave my lab after two years and do not know how to raise it.", status: "open", ends_on: day(12), erased_on: null,
      thanks: { text: "Thank you. Your three questions helped me decide what I want before I spoke to anyone.", profile: "asked" }, messages: [] }] as Obj[],
  adviser: { topics: ["Authorship and credit", "Changing or leaving a lab"], monthly_capacity: 2, active: true, used_this_month: 1, verified: true, basis: "Career checked by Agora staff" } as Obj | null,
  offers: [{ offer_id: "eo_1", topics: "Conflict with a supervisor", situation: "My supervisor asks me to work every weekend and says my contract depends on it.", answer_by: day(2) }] as Obj[],
  reports: [{ id: "ep_1", reported_role: "requester", reason: "harassment", status: "open", resolution: "", has_messages: true, reported_on: day(-1) }] as Obj[],
});
let st = seed();
export function resetOutsideEar(): void { st = seed(); }
/** Tests: a member who neither asked nor advises yet. */
export function emptyOutsideEar(): void { st = { requests: [], conversations: [], adviser: null, offers: [], reports: [] }; }

const row = (c: Obj) => ({ id: c.id, role: (c.you as Obj).role, pen_name: (c.counterpart as Obj).pen_name, topics: c.topics, status: c.status, ends_on: c.ends_on, unread: c.id === "ec_2" && c.status === "open" });
const view = (c: Obj) => ({ ...c, framing: FRAMING, crisis: CRISIS, ...(c.status === "open" ? {} : { messages: [], situation: "" }) });
function end(c: Obj): void {
  Object.assign(c, { status: "closed", erased_on: day(7) });
  const r = st.requests.find((x) => x.conversation_id === c.id);
  if (r) Object.assign(r, { status: "closed", can_ask_again: true, erased_on: day(7) });
}

export function outsideEarMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/outsideear/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const is = (m: string, p: string) => method === m && path === `/outsideear/${p}`;
  if (is("GET", "resources")) return ok(RESOURCES);
  if (is("GET", "requests")) return ok(st.requests);
  if (is("GET", "conversations")) return ok(st.conversations.map(row));
  if (is("GET", "offers")) return ok(st.offers);
  if (is("GET", "adviser/me")) return st.adviser ? ok(st.adviser) : err(404, "not found");
  if (is("PUT", "adviser")) return ok((st.adviser = { used_this_month: 0, verified: false, basis: "Says they are senior; not checked by Agora", ...st.adviser, ...b }));
  if (is("DELETE", "adviser")) { st.adviser = null; st.offers = []; return ok(null); }
  if (is("POST", "requests")) {
    const r = { id: `er_${st.requests.length + 1}`, topics: b.topics, situation: b.situation, status: "matching", conversation_id: null, asked_on: day(0), search_until: day(10), erased_on: null, can_ask_again: false, shows_pen_name: b.use_pen_name };
    st.requests = [r, ...st.requests];
    return ok(r);
  }
  if (is("GET", "admin/reports")) return ok(st.reports.filter((r) => r.status === "open"));
  let m = /^\/outsideear\/admin\/reports\/([^/]+)\/(open|resolve|identity)$/.exec(path);
  if (m && method === "POST") {
    const r = st.reports.find((x) => x.id === m![1]);
    if (!r) return err(404, "not found");
    if (m[2] === "open") return ok({ ...r, note: "They sent insults after I declined to write a letter.", messages: [{ role: "adviser", body: "I can't write a letter for you." }, { role: "requester", body: "(insult)" }] });
    if (m[2] === "identity") return ok({ user_id: "u_lin", display_name: "Lin Example" });
    return ok(Object.assign(r, { status: "resolved", resolution: b.action }));
  }
  m = /^\/outsideear\/offers\/([^/]+)\/respond$/.exec(path);
  if (m && method === "POST") {
    if (!st.offers.some((o) => o.offer_id === m![1])) return err(404, "not found");
    st.offers = st.offers.filter((o) => o.offer_id !== m![1]);
    return ok(b.accept ? { status: "accepted", conversation_id: "ec_2" } : { status: "passed" });
  }
  m = /^\/outsideear\/requests\/([^/]+)\/(close|again)$/.exec(path);
  if (m && method === "POST") {
    const r = st.requests.find((x) => x.id === m![1]);
    if (!r) return err(404, "not found");
    const c = st.conversations.find((x) => x.id === r.conversation_id);
    if (c) end(c);
    Object.assign(r, { status: "closed", can_ask_again: m[2] === "close", erased_on: day(7) });
    if (m[2] === "close") return ok({ status: "closed" });
    const again = { ...r, id: `er_${st.requests.length + 1}`, status: "matching", conversation_id: null, asked_on: day(0), search_until: day(10), erased_on: null, can_ask_again: false };
    st.requests = [again, ...st.requests];
    return ok(again);
  }
  m = /^\/outsideear\/conversations\/([^/]+)(?:\/(messages|close|report|thanks|thanks\/profile))?$/.exec(path);
  const c = m && st.conversations.find((x) => x.id === m![1]);
  if (!m || !c) return err(404, "not found");
  if (method === "GET" && !m[2]) return ok(view(c));
  if (m[2] === "messages") {
    if (c.status !== "open") return err(409, "conversation closed");
    const you = c.you as Obj;
    c.messages = [...(c.messages as Obj[]), { id: `em_${Date.now()}`, author: you.pid, role: you.role, body: b.body, sent_on: day(0) }];
    return ok({ id: "em", author: you.pid });
  }
  if (m[2] === "close") { end(c); return ok({ status: "closed" }); }
  if (m[2] === "report") { if (b.close) end(c); return ok({ reported: true }); }
  if (m[2] === "thanks") { c.thanks = { text: b.text, profile: b.count_on_profile ? "asked" : "none" }; return ok({ thanked: true }); }
  if (m[2] === "thanks/profile") { const profile = b.accept ? "done" : "declined"; Object.assign(c.thanks as Obj, { profile }); return ok({ profile }); }
  return { hit: false };
}
