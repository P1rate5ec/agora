/** In-memory mock of /v1/securemsg: a key directory and sealed mailbox that, like the real server, only ever holds
 * public keys and ciphertext. `makeSecureServer()` is also used by tests to simulate several members' devices.
 * Simplification: proofs of possession are required but not checked here (services/ tests cover that). */
import { ApiError } from "@/lib/api/http";
import type { HistoryEntry, SecureApi, SecureGroup } from "@/lib/api/securemsg";
import { canonicalText, randomBytes, b64e, sha256Hex, utf8 } from "@/lib/securemsg/base";
import { deviceFingerprint } from "@/lib/securemsg/directory";

type Obj = Record<string, unknown>;
export interface MockDevice {
  device_id: string; user_id: string; suite: "openpgp" | "agora-e2e/v1"; bundle: Obj | null; openpgp_key: string | null; fingerprint: string;
  state: "active" | "pending" | "revoked"; name: string; created_at: string; approved_by: string | null; recovery_ready_at: string | null;
}
export interface MockDelivery { delivery_id: string; device_id: string; user_id: string; msg: Obj; wrapped_key: Obj | null; expires_at: string }
interface MockGroup { conv: string; version: number; owner: string; members: Record<string, "invited" | "joined" | "declined"> }
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

const fail = (status: number, code: string, message: string, extra: Obj = {}): never => {
  const detail = { code, message, ...extra };
  throw new ApiError(status, message, detail, { detail });
};
const gone = (what: string): never => { throw new ApiError(404, `${what} not found`, `${what} not found`); };

export function makeSecureServer(opts: { pq?: boolean; retentionDays?: number; names?: (id: string) => string; people?: (me: string) => string[] | null } = {}) {
  const devices: MockDevice[] = [];
  let deliveries: MockDelivery[] = [];
  const history: Record<string, HistoryEntry[]> = {};
  const groups: MockGroup[] = [];
  const reports: Obj[] = [];
  const cut = new Set<string>(); // "a|b": may no longer reach each other
  const challenges = new Map<string, string>(); // id -> nonce
  const used = new Map<string, string>(); // sender|msg -> ciphertext
  const keyOwner = new Map<string, { user: string; retired: boolean }>();
  let waitHours = 72;
  let n = 0;
  const id = (p: string) => `${p}_${(++n).toString(36)}${Math.random().toString(36).slice(2, 8)}`;
  const suites = opts.pq ? ["agora-e2e/v1", "openpgp"] : ["openpgp"];
  const retention = opts.retentionDays ?? 14;
  const name = (u: string) => opts.names?.(u) ?? u;
  const iso = () => new Date().toISOString();
  const pub = (d: MockDevice) => ({ device_id: d.device_id, suite: d.suite, bundle: d.bundle, openpgp_key: d.openpgp_key, fingerprint: d.fingerprint });
  const own = (d: MockDevice, restored = false) => ({ ...pub(d), state: d.state, name: d.name, created_at: d.created_at, last_used: iso().slice(0, 10),
    approved_by_device_id: d.approved_by, recovery_ready_at: d.recovery_ready_at, restored });
  const live = (u: string) => devices.filter((d) => d.user_id === u && d.state === "active");
  const mine = (me: string, device: unknown, active = true): MockDevice => {
    const d = devices.find((x) => x.device_id === device && x.user_id === me && x.state !== "revoked") ?? gone("device");
    if (active && d.state !== "active") fail(409, "device_pending", "This device is waiting for your approval.");
    return d;
  };
  const inGroup = (conv: unknown, u: string) => groups.some((g) => g.conv === conv && g.members[u] === "joined");
  const mayReach = (a: string, b: string, conv?: unknown) => a === b || (!cut.has(`${a}|${b}`) && !cut.has(`${b}|${a}`)
    && (!opts.people?.(a) || opts.people(a)!.includes(b) || (!!conv && inGroup(conv, a) && inGroup(conv, b))));

  async function log(d: MockDevice, event: HistoryEntry["event"], by?: MockDevice, statement?: string, signature?: unknown): Promise<void> {
    const list = (history[d.user_id] ??= []);
    const e = { user_id: d.user_id, seq: list.length + 1, event, device_id: d.device_id, suite: d.suite, fingerprint: d.fingerprint, at: Math.floor(Date.now() / 1000),
      by_device_id: by?.device_id ?? null, by_fingerprint: by?.fingerprint ?? null, statement: statement ?? null, signature: (signature ?? null) as HistoryEntry["signature"], prev: list.at(-1)?.hash ?? "" };
    list.push({ ...e, hash: await sha256Hex(utf8(canonicalText(e))) });
  }
  async function retire(d: MockDevice): Promise<void> {
    const was = d.state;
    d.state = "revoked";
    const o = keyOwner.get(d.fingerprint);
    if (o) o.retired = true;
    deliveries = deliveries.filter((x) => x.device_id !== d.device_id);
    if (was === "active") await log(d, "removed");
  }
  const view = (g: MockGroup, me: string): SecureGroup => ({
    conv: g.conv, version: g.version, my_state: g.members[me]!, owner_user_id: g.owner, invited_by: g.owner === me ? null : { user_id: g.owner, display_name: name(g.owner) },
    created_at: iso(), members: Object.entries(g.members).filter(([, s]) => s !== "declined").map(([u, s]) => ({ user_id: u, display_name: name(u), state: s as "joined" | "invited", reachable: mayReach(me, u, g.conv) })),
  });

  async function devicesRoute(method: string, path: string, b: Obj, me: string): Promise<unknown> {
    if (path === "/securemsg/devices/challenge") {
      const c = id("ch");
      const nonce = b64e(randomBytes(32)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
      challenges.set(c, nonce);
      return { challenge_id: c, nonce, expires_at: iso() };
    }
    if (path === "/securemsg/devices/me") return { devices: devices.filter((d) => d.user_id === me && d.state !== "revoked").map((d) => own(d)) };
    if (path === "/securemsg/devices") {
      const suite = String(b.suite) as MockDevice["suite"];
      if (!suites.includes(suite)) fail(422, "suite_off", `suite ${suite} is not enabled on this server; use openpgp`);
      if (!challenges.delete(String(b.challenge_id))) fail(422, "bad_challenge", "Ask for a new challenge.");
      if (!b.proof) fail(422, "bad_proof", "This device could not prove that it holds the key.");
      const key = typeof b.openpgp_key === "string" ? b.openpgp_key.trim() : null;
      if (key?.includes("PRIVATE KEY")) fail(422, "private_key", "that is a PRIVATE key. Never paste it anywhere; upload only your public key");
      const parts = { suite, bundle: suite === "openpgp" ? null : (b.bundle as Obj), openpgp_key: suite === "openpgp" ? key : null };
      const fingerprint = (await deviceFingerprint(parts as never)) ?? fail(422, "bad_key", "That is not a usable public key.");
      const owner = keyOwner.get(fingerprint);
      if (owner) {
        if (owner.user !== me) fail(422, "key_in_use", "This key cannot be used here. Make a new one.");
        const same = devices.find((d) => d.fingerprint === fingerprint && d.state !== "revoked") ?? fail(422, "key_removed", "You removed this key before. Make a new one.");
        Object.assign(same, parts);
        return own(same, true);
      }
      const first = !(history[me]?.length);
      const d: MockDevice = { device_id: id("dev"), user_id: me, ...parts, fingerprint, state: first ? "active" : "pending", name: String(b.name ?? ""), created_at: iso(), approved_by: null, recovery_ready_at: null };
      devices.push(d);
      keyOwner.set(fingerprint, { user: me, retired: false });
      if (first) await log(d, "added");
      return own(d);
    }
    if (path === "/securemsg/devices/approve") {
      const d = mine(me, b.device_id, false);
      const by = mine(me, b.approver_device_id);
      const nonce = challenges.get(String(b.challenge_id)) ?? fail(422, "bad_challenge", "Ask for a new challenge.");
      challenges.delete(String(b.challenge_id));
      Object.assign(d, { state: "active", approved_by: by.device_id, recovery_ready_at: null });
      const signed = ["agora-securemsg/approve/v1", me, by.device_id, by.fingerprint, d.device_id, d.fingerprint, nonce].join("|");
      await log(d, "approved", by, signed, b.proof);
      return own(d);
    }
    if (path === "/securemsg/devices/recover") {
      const d = mine(me, b.device_id, false);
      d.recovery_ready_at ??= new Date(Date.now() + waitHours * 3600_000).toISOString();
      return own(d);
    }
    if (path === "/securemsg/devices/recover/finish") {
      const d = mine(me, b.device_id, false);
      if (!d.recovery_ready_at || Date.parse(d.recovery_ready_at) > Date.now()) fail(409, "recovery_wait", "This device cannot take over yet.");
      for (const x of devices.filter((y) => y.user_id === me && y !== d && y.state !== "revoked")) await retire(x);
      Object.assign(d, { state: "active", recovery_ready_at: null });
      await log(d, "reset");
      return own(d);
    }
    const m = /^\/securemsg\/devices\/([^/]+)(?:\/(prekey|name|key))?$/.exec(path)!;
    const d = mine(me, decodeURIComponent(m[1]!), false);
    if (method === "DELETE") { await retire(d); return { revoked: d.device_id }; }
    if (m[2] === "name") d.name = String(b.name ?? "").slice(0, 40);
    if (m[2] === "prekey") d.bundle = b.bundle as Obj;
    if (m[2] === "key") d.openpgp_key = String(b.openpgp_key).trim();
    return own(d);
  }

  function groupsRoute(method: string, path: string, b: Obj, me: string): unknown {
    if (method === "GET") return { groups: groups.filter((g) => g.members[me]).map((g) => view(g, me)) };
    if (path === "/securemsg/groups") {
      const ids = [...new Set((b.user_ids as string[]) ?? [])].filter((u) => u !== me);
      if (ids.length < 2) fail(422, "group_needed", "A group needs at least two other people.");
      if (ids.length > 9) fail(422, "group_full", "A group can have at most 10 people.");
      if (ids.some((u) => !mayReach(me, u))) fail(422, "not_allowed", "You can only add people you may write to.");
      const g: MockGroup = { conv: `grp${id("c").replace(/[^a-z0-9]/g, "")}xxxxxxxx`.slice(0, 22), version: 1, owner: me, members: { [me]: "joined", ...Object.fromEntries(ids.map((u) => [u, "invited" as const])) } };
      groups.push(g);
      return view(g, me);
    }
    const g = groups.find((x) => x.conv === b.conv && x.members[me]) ?? fail(422, "not_in_group", "You are not in this group.");
    const act = path.split("/").pop();
    const u = String(b.user_id ?? "");
    if (act === "accept") g.members[me] = "joined";
    if (act === "decline") g.members[me] = "declined";
    if (act === "invite" || act === "remove") {
      if (g.owner !== me) fail(422, "not_allowed", "Only the person who started the group can do this.");
      if (act === "invite") g.members[u] = "invited"; else delete g.members[u];
    }
    g.version++;
    if (act === "leave") { delete g.members[me]; return { conv: g.conv, left: true }; }
    return view(g, me);
  }

  function sendRoute(b: Obj, me: string): unknown {
    const mode = String(b.mode);
    const header = (b.header ?? {}) as Obj;
    if (!suites.includes(mode)) fail(422, "suite_off", "unknown or disabled mode");
    if (Object.keys(header).sort().join() !== "conv,msg,suite,v" || header.suite !== mode || header.v !== (mode === "openpgp" ? 2 : 1)) fail(422, "bad_message", "bad header");
    const from = mine(me, b.sender_device_id);
    const ds = (b.deliveries as { device_id: string; wrapped_key?: Obj | null }[]) ?? [];
    if (!ds.length) fail(422, "bad_message", "no recipients");
    const seen = used.get(`${me}|${header.msg}`);
    if (seen !== undefined && seen !== b.ciphertext) fail(409, "message_id_used", "This message id was used before.");
    const max = retention * 86400;
    const ttl = b.expires_in_seconds == null ? max : Math.max(60, Math.min(max, Number(b.expires_in_seconds)));
    const expires_at = new Date(Date.now() + ttl * 1000).toISOString();
    if (seen !== undefined) return { id: String(header.msg), expires_at, duplicate: true, skipped: [] };
    const to = ds.map((x) => ({ x, d: devices.find((y) => y.device_id === x.device_id && y.state === "active" && mayReach(me, y.user_id, header.conv)) }));
    const wrong = to.filter((t) => !t.d).map((t) => t.x.device_id);
    if (wrong.length) fail(422, "unknown_device", "Some devices are not there any more.", { device_ids: wrong });
    if (new Set(to.map((t) => t.d!.user_id).filter((u) => u !== me)).size > 1 && !inGroup(header.conv, me)) fail(422, "group_needed", "Start a group for this.");
    const msg = { id: id("msg"), sender_user_id: me, mode, header, nonce: b.nonce ?? "", ciphertext: b.ciphertext, sender_device_id: from.device_id, accepted_at: iso() };
    used.set(`${me}|${header.msg}`, String(b.ciphertext));
    deliveries.push(...to.map(({ x, d }) => ({ delivery_id: id("dl"), device_id: d!.device_id, user_id: d!.user_id, msg, wrapped_key: x.wrapped_key ?? null, expires_at })));
    return { id: msg.id, expires_at, duplicate: false, skipped: [] };
  }
  function inboxRoute(path: string, b: Obj, me: string): unknown {
    const d = mine(me, b.device_id);
    if (path.endsWith("/ack")) {
      const ids = new Set((b.delivery_ids as string[]) ?? []);
      const before = deliveries.length;
      deliveries = deliveries.filter((x) => !(ids.has(x.delivery_id) && x.device_id === d.device_id));
      return { deleted: before - deliveries.length };
    }
    const all = deliveries.filter((x) => x.device_id === d.device_id && Date.parse(x.expires_at) > Date.now());
    const from = b.after ? all.findIndex((x) => x.delivery_id === b.after) + 1 : 0;
    const limit = Math.min(100, Number(b.limit ?? 50));
    const page = all.slice(from, from + limit);
    const items = page.map((x) => {
      const { sender_device_id, id: _id, ...msg } = x.msg;
      void _id;
      const sd = devices.find((y) => y.device_id === sender_device_id);
      return { delivery_id: x.delivery_id, ...msg, wrapped_key: x.wrapped_key, expires_at: x.expires_at, sender_device: sd ? { ...pub(sd), revoked_at: sd.state === "revoked" ? iso() : null } : null };
    });
    const people = Object.fromEntries(page.map((x) => [String(x.msg.sender_user_id), { display_name: name(String(x.msg.sender_user_id)) }]));
    return { items, next: from + limit < all.length ? page.at(-1)!.delivery_id : null, people };
  }

  async function handle(method: string, path: string, body: unknown, me: string): Promise<Result> {
    const b = (body ?? {}) as Obj;
    const ok = (out: unknown): Result => ({ hit: true, out });
    if (path === "/securemsg/config") {
      return ok({ suites, default_suite: "openpgp", pq_enabled: !!opts.pq, retention_days: retention, max_devices: 10, min_expiry_seconds: 60, message_format: "agora-pgp/v2",
        max_group_members: 10, recovery_wait_hours: waitHours, max_device_name: 40, neutral_user_id: "Agora member", max_body_bytes: 100000 });
    }
    if (path.startsWith("/securemsg/devices")) return ok(await devicesRoute(method, path, b, me));
    if (path.startsWith("/securemsg/groups")) return ok(groupsRoute(method, path, b, me));
    if (path === "/securemsg/bundles/query") {
      const ids = ((b.user_ids as string[]) ?? []).filter((u) => mayReach(me, u, b.conv));
      return ok({ users: Object.fromEntries(ids.filter((u) => live(u).length).map((u) => [u, live(u).map((d) => ({ ...pub(d), added_at: d.created_at }))])),
        info: Object.fromEntries(ids.map((u) => [u, { display_name: name(u), history_seq: history[u]?.length ?? 0, history_head: history[u]?.at(-1)?.hash ?? "" }])) });
    }
    if (path === "/securemsg/history/query") return ok({ entries: mayReach(me, String(b.user_id), b.conv) ? (history[String(b.user_id)] ?? []).filter((e) => e.seq > Number(b.after_seq ?? 0)).slice(0, 200) : [] });
    if (path === "/securemsg/contacts/query") {
      const ids = (opts.people?.(me) ?? [...new Set(devices.map((d) => d.user_id))]).filter((u) => u !== me && name(u).toLowerCase().includes(String(b.q ?? "").toLowerCase()));
      return ok({ people: ids.map((u) => ({ user_id: u, display_name: name(u), has_device: live(u).length > 0 })), more: false });
    }
    if (path === "/securemsg/messages") return ok(sendRoute(b, me));
    if (path === "/securemsg/inbox/fetch" || path === "/securemsg/inbox/ack") return ok(inboxRoute(path, b, me));
    if (path === "/securemsg/reports") { reports.push({ ...b, by: me }); return ok({ report_id: id("rep") }); }
    return { hit: false };
  }

  /** A typed client bound to one member, for tests ("two simulated devices"). */
  function apiFor(userId: string): SecureApi {
    const call = async <T,>(method: string, path: string, body?: unknown): Promise<T> => {
      const r = await handle(method, path, body === undefined ? undefined : structuredClone(body), userId);
      if (!r.hit) throw new Error(`no mock route ${method} ${path}`);
      return structuredClone(r.out) as T;
    };
    const post = <T,>(path: string, body: unknown) => call<T>("POST", `/securemsg${path}`, body);
    return {
      config: () => call("GET", "/securemsg/config"),
      challenge: (purpose) => post("/devices/challenge", { purpose }),
      register: (body) => post("/devices", body),
      myDevices: () => call("GET", "/securemsg/devices/me"),
      renameDevice: (d, nm) => call("PUT", `/securemsg/devices/${d}/name`, { name: nm }),
      renewKey: (d, openpgp_key) => call("PUT", `/securemsg/devices/${d}/key`, { openpgp_key }),
      rotatePrekey: (d, bundle) => call("PUT", `/securemsg/devices/${d}/prekey`, { bundle }),
      approve: (body) => post("/devices/approve", body),
      recover: (body) => post("/devices/recover", body),
      finishRecovery: (device_id) => post("/devices/recover/finish", { device_id }),
      revoke: (d) => call("DELETE", `/securemsg/devices/${d}`),
      bundles: (user_ids, conv) => post("/bundles/query", { user_ids, conv }),
      history: (user_id, after_seq = 0, conv) => post("/history/query", { user_id, after_seq, conv }),
      contacts: (q = "") => post("/contacts/query", { q }),
      groups: () => call("GET", "/securemsg/groups"),
      createGroup: (user_ids) => post("/groups", { user_ids }),
      groupAct: (action, conv) => post(`/groups/${action}`, { conv }),
      leaveGroup: (conv) => post("/groups/leave", { conv }),
      groupMember: (action, conv, user_id) => post(`/groups/${action}`, { conv, user_id }),
      send: (body) => post("/messages", body),
      fetch: (device_id, after, limit = 50) => post("/inbox/fetch", { device_id, limit, after }),
      ack: (device_id, delivery_ids) => post("/inbox/ack", { device_id, delivery_ids }),
      report: (body) => post("/reports", body),
    };
  }

  return {
    handle, apiFor, deliveries: () => deliveries, devices: () => devices, history: () => history, groups: () => groups, reports: () => reports,
    /** Tests: two people can no longer reach each other. */
    disconnect: (a: string, b: string) => { cut.add(`${a}|${b}`); },
    setWaitHours: (h: number) => { waitHours = h; },
    /** Tests: what a hostile server could do to its own records. */
    tamper: (f: (o: { devices: MockDevice[]; deliveries: MockDelivery[]; history: Record<string, HistoryEntry[]> }) => void) => { f({ devices, deliveries, history }); },
  };
}
export type MockSecureServer = ReturnType<typeof makeSecureServer>;

let server = makeSecureServer();
let who: { names: (id: string) => string; people: (me: string) => string[] | null } = { names: (u) => u, people: () => null };
export function resetSecuremsg(opts: { pq?: boolean } = {}): void {
  server = makeSecureServer({ ...opts, names: (u) => who.names(u), people: (m) => who.people(m) });
}
/** The mock router says who is who, so people show by name. */
export function setSecuremsgPeople(w: typeof who): void { who = w; }
export async function securemsgMock(method: string, path: string, body: unknown, me: string): Promise<Result> {
  return path.startsWith("/securemsg/") ? server.handle(method, path, body, me) : { hit: false };
}
/** Tests: the mock-mode server, e.g. to give another fixture member a device. */
export function mockSecureServer(): MockSecureServer {
  return server;
}
