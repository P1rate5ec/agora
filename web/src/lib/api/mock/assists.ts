/** In-memory mock of /v1/assists (services/agora/modules/assists/router.py). */
import type { Mine, Proof, Shown } from "@/components/collab/assists/api";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah" };
const ago = (days: number) => new Date(Date.now() - days * 86400_000).toISOString();

let rows: Mine[] = [];
let n = 0;

function row(over: Partial<Mine> & { giver_id: string; receiver_id: string; text: string }): Mine {
  const id = `as_${++n}`;
  return {
    id, giver_name: NAMES[over.giver_id] ?? "A member", receiver_name: NAMES[over.receiver_id] ?? "A member", context_kind: "other",
    link: null, status: "pending", edited: false, created_at: ago(1), accepted_at: null, sha256: `${n}`.padStart(64, "0"),
    visible: false, edits_left: 5, ...over,
  };
}

export function resetAssists(): void {
  n = 0;
  rows = [
    row({ giver_id: "u_sofia", receiver_id: "u_ada", context_kind: "paper", link: "10.5555/agora.0001",
      text: "You spotted that my bootstrap resampled cells instead of animals. Fixing it saved the main figure of the paper." }),
    row({ giver_id: "u_kwame", receiver_id: "u_ada", status: "accepted", visible: true, accepted_at: ago(8), created_at: ago(9),
      context_kind: "project", text: "Sat with me through two evenings of solver errors until the bloom model ran, which unblocked the grant figures." }),
    row({ giver_id: "u_ada", receiver_id: "u_lin",
      text: "Explained why my implicit scheme blew up and how to split the stiff term, so the simulations finally finished." }),
    row({ giver_id: "u_ada", receiver_id: "u_sofia", status: "accepted", accepted_at: ago(20), created_at: ago(21), visible: true,
      text: "Shared her normalisation script and walked me through it, which let me compare the two datasets fairly." }),
  ];
}
resetAssists();

const shownTo = (a: Mine, me: string): Mine => {
  const { visible, edits_left, ...rest } = a;
  return me === a.receiver_id ? { ...rest, visible } : a.status === "pending" ? { ...rest, edits_left } : rest;
};
const onProfile = (userId: string): Shown[] => rows.filter((a) => a.receiver_id === userId && a.status === "accepted" && a.visible)
  .map((a) => ({ id: a.id, giver_id: a.giver_id, giver_name: a.giver_name, text: a.text, context_kind: a.context_kind, link: a.link,
    created_at: a.created_at, can_verify: true }));
const fail = (status: number, error: string): Result => ({ hit: true, status, error });
const tooShort = (t: string) => t.trim().length < 40 || t.length > 1500;

export function assistsMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown> = {}): Result {
  if (path !== "/assists" && !path.startsWith("/assists/")) return { hit: false };
  const b = (body ?? {}) as { receiver_id?: string; text?: string; context_kind?: string; link?: string; sha256?: string; accept?: boolean; visible?: boolean };
  const offset = Number(query.offset ?? 0);
  const limit = Number(query.limit ?? 50);
  const page = <T>(list: T[]) => list.slice(offset, offset + limit);
  const used = rows.filter((a) => a.giver_id === me && Date.now() - Date.parse(a.created_at) < 86400_000).length;
  if (method === "GET" && path === "/assists/limits") {
    return { hit: true, out: { min_text: 40, max_text: 1500, per_day: 5, left_today: Math.max(5 - used, 0), pair_cooldown_days: 7 } };
  }
  if (method === "GET" && (path === "/assists/received" || path === "/assists/given")) {
    const side = path.endsWith("received") ? "receiver_id" : "giver_id";
    const list = rows.filter((a) => a[side] === me && !(side === "receiver_id" && a.status === "withdrawn"));
    return { hit: true, out: page([...list].sort((x, y) => y.created_at.localeCompare(x.created_at))).map((a) => shownTo(a, me)) };
  }
  if (method === "GET" && path === "/assists/me/export") {
    return { hit: true, out: { assists_given: rows.filter((a) => a.giver_id === me), assists_received: rows.filter((a) => a.receiver_id === me) } };
  }
  if (method === "POST" && path === "/assists") {
    if (b.receiver_id === me) return fail(400, "you cannot give yourself an assist");
    if (tooShort(b.text ?? "")) return fail(400, "say what the help was and what it unblocked (at least 40 characters)");
    if (used >= 5) return fail(429, "assist rate limit reached; try again tomorrow");
    if (rows.some((a) => a.giver_id === me && a.receiver_id === b.receiver_id && Date.now() - Date.parse(a.created_at) < 7 * 86400_000)) {
      return fail(409, "you already thanked this person recently");
    }
    const made = row({ giver_id: me, receiver_id: b.receiver_id!, text: b.text!.trim(), context_kind: b.context_kind ?? null,
      link: b.link ?? null, created_at: new Date().toISOString() });
    rows.push(made);
    return { hit: true, out: shownTo(made, me) };
  }
  const user = /^\/assists\/user\/([^/]+)$/.exec(path);
  if (method === "GET" && user) {
    const items = onProfile(decodeURIComponent(user[1]!));
    return { hit: true, out: { count: items.length, by_kind: {}, by_giver_field: items.length ? { Mathematics: 1 } : {}, recent: page(items) } };
  }
  const one = /^\/assists\/([^/]+)(?:\/(withdraw|respond|visibility|verify|check))?$/.exec(path);
  const a = one && rows.find((x) => x.id === decodeURIComponent(one[1]!));
  if (!one || !a || a.status === "withdrawn") return fail(404, "assist not found");
  const verb = one[2];
  const party = me === a.giver_id || me === a.receiver_id;
  if (verb === "verify" || verb === "check") {
    if (!party && !(a.status === "accepted" && a.visible)) return fail(404, "assist not found");
    if (verb === "check") return { hit: true, out: { matches: (b.text ?? "").trim() === a.text } };
    const proof: Proof = { ok: true, hash_ok: true, text_ok: true, seal_ok: true, sha256: a.sha256, sealed_at: a.created_at,
      canonical: JSON.stringify({ text: a.text }), giver_name: a.giver_name, receiver_name: a.receiver_name,
      statement: "A seal shows this text existed unaltered by that time, recorded under the giver's account. It is not legal proof of anything else." };
    return { hit: true, out: proof };
  }
  if (verb === "respond") {
    if (me !== a.receiver_id) return fail(404, "assist not found");
    if (a.status !== "pending") return fail(409, "already answered");
    if (b.accept && b.sha256 && b.sha256 !== a.sha256) return fail(409, "the writer changed this thank-you; read it again before you accept");
    Object.assign(a, { status: b.accept ? "accepted" : "declined", visible: !!(b.accept && b.visible), accepted_at: b.accept ? new Date().toISOString() : null });
  } else if (verb === "visibility") {
    if (me !== a.receiver_id) return fail(404, "assist not found");
    if (a.status !== "accepted") return fail(409, "accept the assist first");
    a.visible = !!b.visible;
  } else {
    if (me !== a.giver_id) return fail(404, "assist not found");
    if (a.status !== "pending") return fail(409, "this was already answered or withdrawn, so it can no longer be changed");
    if (verb === "withdraw") Object.assign(a, { status: "withdrawn", text: "", link: null });
    else {
      if (tooShort(b.text ?? "")) return fail(400, "say what the help was and what it unblocked (at least 40 characters)");
      Object.assign(a, { text: b.text, context_kind: b.context_kind ?? null, link: b.link ?? null, edited: true,
        edits_left: (a.edits_left ?? 5) - 1, sha256: `${++n}`.padStart(64, "f") });
    }
  }
  return { hit: true, out: shownTo(a, me) };
}
