/** In-memory mock of /v1/favorloops for one member: listings, one proposed loop and one that is on. The staff review
 * queue of this module is mocked in ./staffqueues. */
type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const days = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString();

let items: Obj[] = [];
let loops: (Obj & { id: string; legs: Obj[] })[] = [];
let notes: Record<string, Obj[]> = {};
let n = 0;

const item = (over: Obj): Obj => ({
  id: `fi_${++n}`, kind: "offer", category: "code_review", title: "", description: "", tags: [], hours: 1, region: "",
  remote_ok: true, status: "open", review_reasons: [], expires_at: days(80), lapsed: false, ...over,
});
const listing = (title: string, category: string): Obj => ({ title, description: title, category, hours: 2, remote_ok: true, region: "" });
const leg = (id: string, over: Obj): Obj => ({
  id, giver_id: null, receiver_id: null, giver_name: "", receiver_name: "", status: "pending", category: "other", gives: "",
  gets_for_receiver: "", offer: null, need: null, you_give: false, you_get: false, can_confirm: false, can_fail: false, note: "",
  assist_id: null, assist_missing: null, ...over,
});

export function resetFavorloops(): void {
  n = 0;
  items = [
    item({ title: "Review your statistics code", status: "reserved" }),
    item({ kind: "need", title: "Someone to proofread a thesis chapter", category: "proofreading", status: "reserved" }),
    item({ title: "An hour of help with plotting in R", category: "skill" }),
    item({ kind: "need", title: "Booking time on a confocal microscope", category: "instrument_time", status: "paused" }),
  ];
  loops = [
    { id: "fl_1", status: "proposed", size: 3, started: false, my_answer: null, accepted_count: 1, respond_by: days(5), finish_by: null,
      can_leave: false, can_message: false, created_at: days(-2), legs: [
        leg("lg_1", { you_give: true, giver_name: "You", receiver_name: "Person A", category: "code_review", gives: "Review your statistics code",
          gets_for_receiver: "Check my analysis script", offer: listing("Review your statistics code", "code_review"), need: listing("Check my analysis script", "code_review") }),
        leg("lg_2", { giver_name: "Person A", receiver_name: "Person B", category: "compute" }),
        leg("lg_3", { you_get: true, giver_name: "Person B", receiver_name: "You", category: "proofreading", gives: "Proofread a chapter",
          gets_for_receiver: "Someone to proofread a thesis chapter", offer: listing("Proofread a chapter", "proofreading"), need: listing("Someone to proofread a thesis chapter", "proofreading") }),
      ] },
    { id: "fl_2", status: "active", size: 2, started: true, my_answer: true, accepted_count: 2, respond_by: null, finish_by: days(40),
      can_leave: true, can_message: true, created_at: days(-20), legs: [
        leg("lg_4", { you_give: true, giver_id: "u_ada", receiver_id: "u_lin", giver_name: "You", receiver_name: "Lin", can_fail: true,
          gives: "An hour of help with plotting in R", gets_for_receiver: "Figures for my poster", category: "skill" }),
        leg("lg_5", { you_get: true, giver_id: "u_lin", receiver_id: "u_ada", giver_name: "Lin", receiver_name: "You", can_confirm: true,
          can_fail: true, gives: "Proofread your abstract", gets_for_receiver: "A second pair of eyes on an abstract", category: "proofreading" }),
      ] },
  ];
  notes = { fl_2: [{ id: "fm_1", mine: false, name: "Lin", body: "Thursday after lunch works for me.", created_at: days(-1) }] };
}
resetFavorloops();

function settle(l: Obj & { legs: Obj[] }): void {
  for (const g of l.legs) if (g.status !== "pending") Object.assign(g, { can_confirm: false, can_fail: false });
  l.can_leave = l.legs.some((g) => g.can_fail);
  if (l.status === "active" && l.legs.every((g) => g.status !== "pending")) {
    Object.assign(l, { status: l.legs.some((g) => g.status === "done") ? "completed" : "cancelled", finish_by: null, can_message: false });
  }
}

export function favorloopsMock(method: string, path: string, body: unknown, _me?: string, query: Record<string, unknown> = {}): Res {
  if (!path.startsWith("/favorloops/") || path.startsWith("/favorloops/review") || path === "/favorloops/run") return { hit: false };
  const b = (body ?? {}) as Obj;
  const limit = Number(query.limit ?? 200);
  const seg = path.split("/").slice(2);
  const [area, id, verb] = seg;
  if (area === "items") {
    if (method === "GET") return ok(items.slice(0, limit));
    if (!id) {
      const flagged = /\$|cash|pay|human .*(sample|blood)/i.test(`${b.title} ${b.description}`);
      const made = item({ ...b, status: flagged ? "review" : "open", review_reasons: flagged ? ["money"] : [] });
      items.unshift(made);
      return ok(made);
    }
    const it = items.find((x) => x.id === id);
    if (!it) return err(404, "item not found");
    if (it.status === "reserved") return err(409, "this item is part of a loop; answer or leave the loop first");
    if (method === "PATCH") Object.assign(it, b);
    else if (method === "DELETE") it.status = "withdrawn";
    else Object.assign(it, { status: verb === "pause" ? "paused" : "open", lapsed: false });
    return ok(it);
  }
  if (area === "loops") {
    if (id === "mine") return ok(loops.slice(0, limit));
    const l = loops.find((x) => x.id === id);
    if (!l) return err(404, "loop not found");
    if (verb === "messages") {
      if (method === "POST") (notes[l.id] ??= []).push({ id: `fm_${++n}`, mine: true, name: "You", body: b.body, created_at: days(0) });
      return ok(notes[l.id] ?? []);
    }
    if (verb === "respond") {
      if (l.status !== "proposed") return err(409, "this loop is no longer open for answers");
      if (b.accept) Object.assign(l, { my_answer: true, accepted_count: Number(l.accepted_count) + 1 });
      else Object.assign(l, { status: "declined", my_answer: false, respond_by: null });
    }
    if (verb === "leave") {
      for (const g of l.legs) if ((g.you_give || g.you_get) && g.status === "pending") g.status = "failed";
      settle(l);
    }
    return ok(l);
  }
  const l = loops.find((x) => x.legs.some((g) => g.id === id));
  const g = l?.legs.find((x) => x.id === id);
  if (!l || !g) return err(404, "leg not found");
  if (verb === "confirm") {
    if (g.status !== "pending") return err(409, "leg already closed");
    g.status = b.status;
    if (b.status === "done") Object.assign(g, { note: b.note, assist_id: "as_1" });
  }
  settle(l);
  return ok(l);
}
