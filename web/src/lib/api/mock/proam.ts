/** In-memory mock of /v1/proam (the staff review queue is in ./staffqueues). The member is both an amateur with work
 * in progress and a researcher with one request that has an offer and data to check. */
import type { MyClaim, Offer, ProamRequestView, Sent } from "../proam";

type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

let requests: ProamRequestView[] = [];
let claims: MyClaim[] = [];
let offers: Record<string, Offer[]> = {};
let sent: Record<string, Sent[]> = {};
let profile: Obj | null = null;
let owner: string | null = null;
let n = 0;

const day = (ahead: number) => new Date(Date.now() + ahead * 86400_000).toISOString();
function req(over: Partial<ProamRequestView>): ProamRequestView {
  return { id: `pr_${++n}`, title: "", kind: "observation", specs: "", data_format: { fields: { magnitude: { type: "number", min: 0, max: 20 } }, order: ["magnitude"] },
    status: "open", deadline: day(14), region: "", required_equipment: [], required_skills: [], credit_type: "acknowledgement", safety_notes: "",
    requester_id: "u_sofia", requester_name: "Sofia R.", pay_amount_minor: null, currency: "USD", max_takers: 3, spots_left: 3, ...over };
}

export function resetProam(): void {
  n = 0;
  owner = null;
  profile = null;
  requests = [
    req({ title: "Nightly brightness of a variable star", specs: "Measure the V magnitude once a night for two weeks.", region: "CA", required_equipment: ["telescope"],
      match_score: 3.5, spots_left: 2, data_format: { fields: { magnitude: { type: "number", min: 0, max: 20 }, sky: { type: "enum", values: ["clear", "hazy"] }, checked: { type: "boolean", required: false } }, order: ["magnitude", "sky", "checked"] } }),
    req({ title: "Count meteors during the shower", specs: "Record for one hour after midnight and count the meteors.", required_equipment: ["camera"], requester_id: "u_kwame", requester_name: "Kwame A.",
      data_format: { fields: { meteors: { type: "integer", min: 0 } }, order: ["meteors"] } }),
  ];
  claims = [{ id: "pc_1", request_id: "pr_1", status: "assigned", title: requests[0]!.title, available: true, note: "", created_at: day(-3), escrow_deal_id: null,
    request_status: "open", requester_id: "u_sofia", requester_name: "Sofia R.", deadline: requests[0]!.deadline, credit_type: "acknowledgement", can_submit: true }];
  offers = {};
  sent = {};
}
resetProam();

/** The signed-in member's own request, created on first use so it belongs to them. */
function seed(me: string): void {
  if (owner === me) return;
  owner = me;
  const r = req({ title: "Weather readings during the heat wave", kind: "data_collection", specs: "Log the temperature every hour for three days.", requester_id: me, requester_name: "You",
    required_equipment: ["weather_station"], offers_waiting: 1, to_check: 1, spots_left: 1,
    data_format: { fields: { temperature: { type: "number", unit: "°C" } }, order: ["temperature"] } });
  requests.push(r);
  offers[r.id] = [
    { id: "pc_o1", user_id: "u_lin", display_name: "Lin H.", status: "pending", note: "I have a station in my garden.", tier: "newcomer", region: "CA-ON", equipment: ["weather_station"], escrow_deal_id: null },
    { id: "pc_o2", user_id: "u_kwame", display_name: "Kwame A.", status: "assigned", note: "", tier: "contributor", region: "CA-QC", equipment: ["weather_station"], escrow_deal_id: null },
  ];
  sent[r.id] = [{ id: "ps_o1", claim_id: "pc_o2", user_id: "u_kwame", display_name: "Kwame A.", status: "submitted", review_note: "", metadata: { temperature: 31.5 },
    notes: "Sensor in shade.", links: ["https://example.org/log.csv"], created_at: day(-1), credit: null }];
}

const ok = (out: unknown): Result => ({ hit: true, out });
const fail = (status: number, error: string): Result => ({ hit: true, status, error });

export function proamMock(method: string, path: string, body: unknown, me: string, query: Obj): Result {
  if (!path.startsWith("/proam/") || path.startsWith("/proam/review-queue")) return { hit: false };
  seed(me);
  const b = (body ?? {}) as Obj;
  const at = (re: RegExp) => re.exec(path)?.[1];
  const page = <T,>(rows: T[]) => rows.slice(Number(query.offset ?? 0), Number(query.offset ?? 0) + Number(query.limit ?? 100));
  if (path === "/proam/profile") {
    if (method === "GET") return profile ? ok(profile) : fail(404, "no profile");
    if (/\d\.\d{3,}/.test(String(b.region))) return fail(400, "region must be a coarse place such as 'CA-ON' or 'Ontario'");
    profile = { user_id: me, tier: "newcomer", accepted_count: 0, record: [], ...b };
    return ok(profile);
  }
  const other = at(/^\/proam\/profiles\/([^/]+)$/);
  if (other) {
    return ok({ user_id: other, skills: ["photometry"], equipment: [{ kind: "weather_station", detail: "Home station" }], region: "CA-ON", bio: "", visible: true,
      tier: "contributor", accepted_count: 1, record: [{ title: "Spring frost log", credit_type: "acknowledgement", at: day(-40) }] });
  }
  if (path === "/proam/requests" && method === "GET") {
    const has = (x: unknown) => String(x ?? "").toLowerCase();
    return ok(page(requests.filter((r) => r.requester_id !== me && r.status === "open" && (!query.kind || r.kind === query.kind)
      && (!query.equipment || r.required_equipment.includes(String(query.equipment))) && (!query.q || has(`${r.title} ${r.specs}`).includes(has(query.q))))));
  }
  if (path === "/proam/requests" && method === "POST") {
    const held = !!(b.declared_hazards || b.declared_human_subjects || b.declared_protected_species);
    const r = req({ ...(b as Partial<ProamRequestView>), requester_id: me, requester_name: "You", status: held ? "pending_review" : "open", spots_left: Number(b.max_takers ?? 3) });
    requests.push(r);
    return ok(r);
  }
  if (path === "/proam/requests/mine") return ok(page(requests.filter((r) => r.requester_id === me)));
  if (path === "/proam/claims/mine") return ok(page(claims));
  let id = at(/^\/proam\/requests\/([^/]+)/);
  if (id) {
    const r = requests.find((x) => x.id === id);
    if (!r) return fail(404, "request not found");
    if (path.endsWith("/claim")) {
      if (claims.some((c) => c.request_id === id && ["pending", "assigned"].includes(c.status))) return fail(409, "you already took this request");
      claims.unshift({ id: `pc_${++n}`, request_id: r.id, status: "pending", title: r.title, available: true, note: String(b.note ?? ""), created_at: day(0), escrow_deal_id: null,
        request_status: r.status, requester_name: r.requester_name, deadline: r.deadline, credit_type: r.credit_type, can_submit: false });
      return ok({ claim_id: claims[0]!.id });
    }
    if (path.endsWith("/claims")) return ok(offers[id] ?? []);
    if (path.endsWith("/submissions")) return ok(sent[id] ?? []);
    if (path.endsWith("/matches")) return ok(r.status === "open" ? [{ user_id: "u_lin", display_name: "Lin H.", equipment: ["weather_station"], region: "CA-ON" }] : []);
    if (path.endsWith("/close")) r.status = "closed";
    else if (path.endsWith("/deadline")) Object.assign(r, { deadline: String(b.deadline), status: "open" });
    else if (method === "PUT") Object.assign(r, b);
    return ok(r);
  }
  const offer = Object.values(offers).flat().find((o) => path.startsWith(`/proam/claims/${o.id}/`));
  if (offer) {
    if (path.endsWith("/decide")) offer.status = b.accept ? "assigned" : "declined";
    if (path.endsWith("/release")) offer.status = "released";
    return ok({ status: offer.status });
  }
  id = at(/^\/proam\/claims\/([^/]+)\//);
  if (id) {
    const c = claims.find((x) => x.id === id);
    if (!c) return fail(404, "claim not found");
    if (path.endsWith("/withdraw")) Object.assign(c, { status: "withdrawn", can_submit: false, submission: undefined });
    if (path.endsWith("/submissions")) {
      Object.assign(c, { can_submit: false, submission: { id: `ps_${++n}`, status: "submitted", review_note: "", metadata: b.metadata, notes: b.notes, links: b.links, created_at: day(0) } });
      return ok({ submission_id: c.submission!.id, status: "submitted" });
    }
    return ok({ status: c.status });
  }
  const s = Object.values(sent).flat().find((x) => path.startsWith(`/proam/submissions/${x.id}/`));
  if (s) {
    if (path.endsWith("/decide")) {
      if (!b.accept && !String(b.note ?? "").trim()) return fail(400, "say why it was not accepted, so they can put it right");
      Object.assign(s, { status: b.accept ? "accepted" : "rejected", review_note: String(b.note ?? ""), credit: b.accept ? { recorded: false, note: "Listed on the record as promised." } : null });
    }
    return ok({ status: s.status });
  }
  const mine = claims.find((c) => c.submission && path === `/proam/submissions/${c.submission.id}/withdraw`);
  if (mine) {
    mine.submission!.status = "withdrawn";
    mine.can_submit = mine.status === "assigned";
    return ok({ status: "withdrawn" });
  }
  return fail(404, "not found");
}
