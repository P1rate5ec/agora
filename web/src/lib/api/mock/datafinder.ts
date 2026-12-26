/** In-memory mock of /v1/datafinder: names stay hidden until a group agrees; deals are off, as at launch. */
type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

let cards: Obj[] = [];
let mine: Obj[] = [];
let inbox: Obj[] = [];
let n = 0;

const ago = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();
const card = (over: Obj): Obj => ({ id: `dc_${++n}`, group_id: "g_bayes", organism: "", size_bucket: "medium", conditions: [], share_conditions: false,
  access_terms: "on_request", rights_status: "group", active: true, can_remove: true, ...over });
const SHOWN = { modality: "single-cell RNA-seq", organism: "zebrafish", size_bucket: "large", access_terms: "collaboration", conditions: [] };

export function resetDatafinder(): void {
  n = 0;
  cards = [card({ modality: "MRI", organism: "mouse", conditions: ["brain"] })];
  mine = [{ id: "dr_1", status: "pending", dataset: SHOWN, message: "We study fin regeneration and could reuse this.", created_at: ago(20), can_withdraw: true }];
  inbox = [{ id: "dr_2", status: "pending", dataset: { modality: "MRI", organism: "mouse", size_bucket: "medium", access_terms: "on_request" },
    message: "Could we compare your scans with our cohort?", created_at: ago(5), can_decide: true, searcher: null, searcher_fields: ["Neuroscience"],
    conversation_group_id: null, deal_id: null, can_propose_deal: false }];
}
resetDatafinder();

export function datafinderMock(method: string, path: string, body: unknown): Result {
  if (!path.startsWith("/datafinder")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const ok = (out: unknown): Result => ({ hit: true, out });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  if (path === "/datafinder/config") return ok({ deals: false, searches_per_day: 10, answer_days: 30 });
  if (path === "/datafinder/search") {
    const hit = String(b.text).toLowerCase().includes("zebrafish");
    return ok({ count: hit ? 1 : 0, limited: false, datasets: hit ? [{ ref: `hit_${++n}`, ...SHOWN }] : [] });
  }
  let m = /^\/datafinder\/hits\/[^/]+\/request$/.exec(path);
  if (m) {
    const r = { id: `dr_${++n + 10}`, status: "pending", dataset: SHOWN, message: b.message, created_at: new Date().toISOString(), can_withdraw: true };
    mine.unshift(r);
    return ok(r);
  }
  if (path === "/datafinder/requests") return ok(mine);
  m = /^\/datafinder\/requests\/([^/]+)\/(withdraw|decide)$/.exec(path);
  if (m) {
    const r = (m[2] === "withdraw" ? mine : inbox).find((x) => x.id === m![1]);
    if (!r) return err(404, "request not found");
    if (r.status !== "pending") return err(409, "this request is no longer waiting");
    if (m[2] === "withdraw") Object.assign(r, { status: "withdrawn", can_withdraw: false });
    else if (b.reveal) Object.assign(r, { status: "revealed", can_decide: false, searcher: { user_id: "u_lin", display_name: "Lin Huang" }, searcher_fields: [], conversation_group_id: "g_bayes" });
    else Object.assign(r, { status: "declined", can_decide: false, searcher_fields: [] });
    return ok(r);
  }
  m = /^\/datafinder\/groups\/([^/]+)\/(cards|requests)$/.exec(path);
  if (m) {
    const gid = m[1]!;
    if (m[2] === "requests") return ok(gid === "g_bayes" ? inbox : []);
    if (method === "POST") {
      const c = card({ ...b, group_id: gid });
      cards.unshift(c);
      return ok(c);
    }
    return ok(cards.filter((c) => c.group_id === gid));
  }
  m = /^\/datafinder\/cards\/([^/]+)$/.exec(path);
  if (m && method === "DELETE") {
    const c = cards.find((x) => x.id === m![1]);
    if (!c) return err(404, "card not found");
    Object.assign(c, { active: false, can_remove: false });
    return ok(c);
  }
  return err(404, "Not found");
}
