/** In-memory mock of /v1/folklore (member routes; staff routes are in ./staffqueues). Status changes happen only in
 * the daily batch, so voting here never changes what is shown. */
import type { Entry, ReviewAsk, Statement } from "../folklore";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

let entries: Entry[] = [];
let mine: Statement[] = [];
let reviews: ReviewAsk[] = [];
let n = 0;

export function resetFolklore(): void {
  n = 0;
  entries = [{ id: "fk_1", scope: { kind: "instrument", name: "cryo-em" }, confirmations: "5-9", last_confirmed: "2026-11", reported: false,
    text: "Grids usually need twice the glow discharge time the manual gives before the ice is usable." }];
  mine = [{ id: "fk_2", scope: { kind: "method", name: "pattern formation" }, status: "pending", confirmations: null, enough_insiders: false, can_withdraw: true,
    text: "Reviewers expect a noise sweep even when the paper is about the deterministic system." }];
  reviews = [{ review_id: "fr_1", scope: { kind: "field", name: "mathematics" }, reconfirm: false, text: "Referees read the figures and the theorem statements before anything else." }];
}
resetFolklore();

export function folkloreMock(method: string, path: string, body: unknown, _me: string, query: Record<string, unknown>): Result {
  if (!path.startsWith("/folklore") || path.startsWith("/folklore/admin")) return { hit: false };
  const b = (body ?? {}) as Record<string, string>;
  const ok = (out: unknown): Result => ({ hit: true, out });
  const missing: Result = { hit: true, status: 404, error: "not found" };
  if (method === "GET" && path === "/folklore/scopes") return ok({ scopes: ["pattern formation", "mathematics"], kinds: [], min_confirmations: 5 });
  if (method === "GET" && path === "/folklore/entries") {
    const q = String(query.q ?? "").toLowerCase();
    const kind = String(query.scope_kind ?? "");
    return ok(entries.filter((x) => (!kind || x.scope.kind === kind) && (!q || `${x.text} ${x.scope.name}`.toLowerCase().includes(q))));
  }
  if (method === "GET" && path === "/folklore/statements/mine") return ok(mine);
  if (method === "GET" && path === "/folklore/reviews") return ok(reviews);
  if (method === "POST" && path === "/folklore/statements") {
    if ((b.text ?? "").trim().length < 10) return { hit: true, status: 400, error: "scope name and a statement of 10 to 1000 characters are required" };
    const s: Statement = { id: `fk_new${++n}`, scope: { kind: b.scope_kind!, name: b.scope_name!.toLowerCase() }, text: b.text!.trim(), status: "pending",
      confirmations: null, enough_insiders: true, can_withdraw: true };
    mine = [s, ...mine];
    return ok({ id: s.id, status: s.status });
  }
  let m = /^\/folklore\/statements\/([^/]+)\/withdraw$/.exec(path);
  if (m) {
    const s = mine.find((x) => x.id === m![1]);
    if (!s) return missing;
    s.status = "withdrawn";
    s.can_withdraw = false;
    return ok({ status: "withdrawn" });
  }
  m = /^\/folklore\/reviews\/([^/]+)$/.exec(path);
  if (m) {
    if (!reviews.some((r) => r.review_id === m![1])) return missing;
    reviews = reviews.filter((r) => r.review_id !== m![1]);
    return ok({ recorded: true });
  }
  m = /^\/folklore\/entries\/([^/]+)\/report$/.exec(path);
  if (m) {
    const x = entries.find((y) => y.id === m![1]);
    if (!x) return missing;
    x.reported = true;
    return ok({ reported: true });
  }
  return { hit: false };
}
