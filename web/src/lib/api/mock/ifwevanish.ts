/** In-memory mock of the If We Vanish routes. The key pieces are real: they are made here with the same functions the
 * browser uses, so an agent can pass a piece on and a recipient can open a deposit without a server. */
import { blobB64, sealFile } from "@/components/collab/if-we-vanish/sealing";
import { makeShareEnvelopes } from "@/lib/crypto/recovery";
import { b64d, generateIdentity, type Envelope, type Identity } from "@/lib/vault/crypto";
import { fingerprint } from "@/lib/vault/fingerprint";
import type { Can, Deposit, DepositBody, DepositSummary, Role, ShareBody } from "../ifwevanish";
import { vaultMock } from "./vault";

type Out = { hit: boolean; out?: unknown; status?: number; error?: string };
interface Row extends Deposit { client_ref?: string; ciphertext?: string; ref: string; given: Record<string, string[]> }
const DAY = 86_400_000;
const iso = (days: number) => new Date(Date.now() + days * DAY).toISOString();
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah", u_noor: "Noor Haddad", u_tomas: "Tomas Berg", u_mira: "Mira Solheim" };
const GROUPS: Record<string, string> = { g_bayes: "Bayesian Methods Reading Group", g_plankton: "Plankton Modelling" };
const INSIDE: Record<string, string[]> = { g_bayes: ["u_lin", "u_sofia"], g_plankton: ["u_kwame"] };  // a group's own people cannot be named
const NO_KEY = "u_noor";  // one person who has not set up a vault key yet
const TEXT = "The weights are in the public archive under the title of this deposit.\nStart with README, then run make reproduce.";

let rows: Row[] | null = null;
let ids: Record<string, Identity> = {};
let made: Record<string, { sha256: string; copy: string; pieces: { contact_id: string; envelope: Envelope }[] }> = {};
export function resetIfwevanish(): void { rows = null; ids = {}; made = {}; }

const keyOf = (me: string) => (vaultMock("GET", `/vault/keys/${me}`, null, me).out as { public_key?: string } | undefined)?.public_key ?? null;
/** Another person's vault key in the mock (made on first use). */
export async function mockPerson(id: string): Promise<Identity> { return (ids[id] ??= await generateIdentity()); }

function row(id: string, over: Partial<Row>): Row {
  const agents = ["u_lin", "u_sofia", "u_kwame"].map((user_id) => ({ user_id, accepted: true, approved: false, ready: true }));
  return {
    id, title: "", group_id: null, company_id: "u_ada", depositor_name: "", state: "active", mode: "threshold", version: 1, artifact_sha256: "c4".repeat(32),
    k: 2, arbiter_id: null, heartbeat_days: 30, challenge_days: 14, last_heartbeat_at: iso(-21), next_due_at: iso(9), trigger: {}, challenge_until: null,
    released_at: null, cancel_at: null, your_roles: [], can: [], names: NAMES, agents, beneficiaries: [], can_resplit: false, has_copy: true, ciphertext_location: {},
    health: { level: "ok", reasons: [], agents_ready: 3, agents_needed: 2, agents_named: 3 },
    history: [{ action: "deposited", by: "u_ada", at: iso(-51) }, { action: "heartbeat", by: "u_ada", at: iso(-21) }], ref: `iwv-${id}`.padEnd(20, "0"), given: {}, ...over,
  };
}
const agent = (user_id: string, over = {}) => ({ user_id, accepted: true, approved: false, ready: true, ...over });
const receives = (user_id: string, licence_ref = "") => ({ user_id, licence_ref, active_until: null, active: true });

function seed(): Row[] {
  return [
    row("iwv_ours", { title: "Season forecast model, weights and code", group_id: "g_bayes", depositor_name: GROUPS.g_bayes, beneficiaries: [receives("u_noor", "Licence 2026-04")],
      agents: [agent("u_mira"), agent("u_tomas"), agent("u_kwame", { accepted: false })],
      health: { level: "thin", reasons: ["agents_not_accepted"], agents_ready: 3, agents_needed: 2, agents_named: 3 } }),
    row("iwv_agent", { title: "Coral imaging pipeline", company_id: "u_out", depositor_name: "Reef Imaging Group", state: "releasable", next_due_at: null, challenge_until: iso(-1),
      trigger: { kind: "missed_heartbeat", at: iso(-15) }, agents: [agent("u_ada"), agent("u_lin", { approved: true }), agent("u_kwame")], k: 3, beneficiaries: [receives("u_sofia")],
      history: [{ action: "deposited", by: null, at: iso(-90) }, { action: "trigger", by: null, kind: "missed_heartbeat", at: iso(-15) }, { action: "challenge_window_closed", by: null, at: iso(-1) }, { action: "agent_approved", by: "u_lin", at: iso(-0.5) }] }),
    row("iwv_mine", { title: "Field station handover notes", company_id: "u_out", depositor_name: "Alpine Field Station", state: "released", next_due_at: null, released_at: iso(-2),
      trigger: { kind: "dissolution", at: iso(-20) }, beneficiaries: [receives("u_ada", "Partner agreement")], history: undefined }),
    row("iwv_late", { title: "Plankton counts, raw images", group_id: "g_plankton", company_id: "u_kwame", depositor_name: GROUPS.g_plankton, state: "release_pending", next_due_at: null,
      last_heartbeat_at: iso(-34), challenge_until: iso(10), trigger: { kind: "missed_heartbeat", at: iso(-4) }, agents: [agent("u_sofia"), agent("u_mira")], beneficiaries: [receives("u_noor")] }),
  ];
}

function roles(d: Row, me: string): Role[] {
  const out: Role[] = [];
  if (d.group_id === "g_bayes" || (!d.group_id && d.company_id === me)) out.push("company");
  else if (d.group_id) out.push("member");
  if (d.agents.some((a) => a.user_id === me)) out.push("agent");
  if (d.arbiter_id === me) out.push("arbiter");
  if (d.beneficiaries.some((b) => b.user_id === me && b.active)) out.push("beneficiary");
  return out;
}
function view(d: Row, me: string): Deposit {
  const r = roles(d, me);
  const live = ["active", "release_pending", "releasable"].includes(d.state);
  const has = (...x: Role[]) => x.some((y) => r.includes(y));
  const deciding = d.state === "releasable" || (d.state === "released" && d.mode === "threshold");
  const all: [Can, boolean][] = [["check_in", live && has("company", "member")], ["manage", d.state === "active" && has("company")],
    ["report_gone", d.state === "active" && has("agent", "beneficiary")], ["report_breach", d.state === "active" && has("arbiter")], ["decide", deciding && has("agent")],
    ["withdraw_approval", d.state === "releasable" && d.agents.some((a) => a.user_id === me && a.approved)], ["receive", d.state === "released" && has("beneficiary")],
    ["leave", live && has("agent", "arbiter", "beneficiary")]];
  const { client_ref: _c, ciphertext: _x, ref: _r, given: _g, ...out } = d;
  void _c; void _x; void _r; void _g;
  const mine = d.agents.find((a) => a.user_id === me);
  return { ...out, ...(mine ? { your_agent: { accepted: mine.accepted, approved: mine.approved } } : {}), your_roles: r, can: all.filter(([, ok]) => ok).map(([c]) => c) };
}
function summary(d: Row, me: string): DepositSummary {
  const v = view(d, me);
  const mine = d.agents.find((a) => a.user_id === me);
  return { id: d.id, title: d.title, state: d.state, mode: d.mode, your_roles: v.your_roles, depositor_name: d.depositor_name, next_due_at: d.next_due_at, challenge_until: d.challenge_until,
    cancel_at: d.cancel_at, trigger_kind: d.trigger.kind ?? null, health: d.health.level,
    needs_you: (v.can.includes("check_in") && d.state !== "active") || (d.state === "releasable" && !!mine && !mine.approved) || (d.state === "active" && !!mine && !mine.accepted) || v.can.includes("receive") };
}

/** The material and key pieces of a sample deposit, all locked to `pub` (the viewer's own vault key). */
async function material(d: Row, pub: string) {
  if (made[d.id + pub]) return made[d.id + pub]!;
  const sealed = await sealFile(new File([TEXT], "handover.txt", { type: "text/plain" }));
  const pieces = await makeShareEnvelopes(b64d(sealed.keyB64), d.ref, d.k, d.agents.map((a) => ({ id: a.user_id, publicKeyB64: pub })));
  return (made[d.id + pub] = { sha256: sealed.sha256, copy: await blobB64(sealed.blob), pieces });
}

const no = (status: number, error: string): Out => ({ hit: true, status, error });
const setAgents = (d: Row, b: { release_agents: string[]; k: number }) => {
  d.agents = b.release_agents.map((u) => d.agents.find((a) => a.user_id === u) ?? agent(u, { accepted: false }));
  d.k = b.k;
  d.health = { level: "ok", reasons: [], agents_ready: d.agents.length, agents_needed: d.k, agents_named: d.agents.length };
};

export async function ifwevanishMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown> = {}): Promise<Out> {
  if (!path.startsWith("/ifwevanish/")) return { hit: false };
  rows ??= seed();
  const b = (body ?? {}) as Record<string, unknown>;
  const ok = (out: unknown): Out => ({ hit: true, out });
  if (path === "/ifwevanish/people") return ok({ items: Object.keys(NAMES).filter((u) => u !== me && !INSIDE[String(query.group_id)]?.includes(u)).map((user_id) => ({ user_id, display_name: NAMES[user_id] })) });
  if (path === "/ifwevanish/people/keys") {
    return ok(await Promise.all(String(query.user_ids).split(",").map(async (user_id) => {
      const public_key = user_id === NO_KEY ? null : user_id === me ? keyOf(me) : (await mockPerson(user_id)).publicKeyB64;
      return { user_id, can_name: true, public_key, fingerprint: public_key && fingerprint(public_key) };
    })));
  }
  if (path === "/ifwevanish/deposits" && method === "GET") return ok({ items: rows.filter((d) => roles(d, me).length).map((d) => summary(d, me)), next_offset: null });
  if (path === "/ifwevanish/deposits" && method === "POST") {
    const x = body as DepositBody;
    const twin = rows.find((d) => d.client_ref === x.client_ref);
    if (twin) return ok(view(twin, me));
    const d = row(`iwv_${rows.length + 1}`, {
      title: x.title, group_id: x.group_id ?? null, company_id: me, depositor_name: x.group_id ? GROUPS[x.group_id]! : NAMES[me]!, client_ref: x.client_ref, mode: x.shares ? "threshold" : "server",
      artifact_sha256: x.artifact_sha256, ciphertext: x.ciphertext_b64, ciphertext_location: x.ciphertext_location ?? {}, has_copy: !!x.ciphertext_b64, can_resplit: !x.shares || !!x.owner_envelope,
      arbiter_id: x.arbiter_id ?? null, heartbeat_days: x.heartbeat_days, challenge_days: x.challenge_days, last_heartbeat_at: iso(0), next_due_at: iso(x.heartbeat_days),
      beneficiaries: x.beneficiaries.map((r) => ({ ...receives(r.user_id, r.licence_ref), active_until: r.active_until ?? null })), agents: [], history: [{ action: "deposited", by: me, at: iso(0) }],
    });
    setAgents(d, x);
    rows.unshift(d);
    return ok(view(d, me));
  }
  const m = /^\/ifwevanish\/deposits\/([^/]+)(\/.*)?$/.exec(path);
  const d = m && rows.find((x) => x.id === m[1]);
  if (!m || !d || !roles(d, me).length) return no(404, "deposit not found");
  const what = `${method} ${m[2] ?? ""}`;
  const note = (action: string, more = {}) => { d.history = [...(d.history ?? []), { action, by: me, at: iso(0), ...more }]; };
  const done = () => ok(view(d, me));
  if (what === "GET ") return done();
  if (what === "PATCH ") { Object.assign(d, b, "arbiter_id" in b ? { arbiter_id: b.arbiter_id || null } : {}); d.next_due_at = new Date(Date.parse(d.last_heartbeat_at!) + d.heartbeat_days * DAY).toISOString(); note("settings_changed"); return done(); }
  if (what === "POST /heartbeat") {
    if (d.state === "released") return no(409, "this deposit is released");
    Object.assign(d, { state: "active", trigger: {}, challenge_until: null, last_heartbeat_at: iso(0), next_due_at: iso(d.heartbeat_days) });
    note("heartbeat");
    return done();
  }
  if (what === "POST /accept") { d.agents.forEach((a) => { if (a.user_id === me) a.accepted = true; }); note("agent_accepted"); return done(); }
  if (what === "POST /cancel") { d.cancel_at = iso(7); note("cancel_requested"); return done(); }
  if (what === "POST /cancel/stop") { d.cancel_at = null; note("cancel_stopped"); return done(); }
  if (what === "POST /leave") {
    if (b.role === "agent") d.agents = d.agents.filter((a) => a.user_id !== me);
    if (b.role === "beneficiary") d.beneficiaries = d.beneficiaries.filter((x) => x.user_id !== me);
    if (b.role === "arbiter") d.arbiter_id = null;
    return ok({ left: true });
  }
  if (what === "POST /dissolution" || what === "POST /breach") {
    const kind = what.endsWith("breach") ? "breach" : "dissolution";
    Object.assign(d, { state: "release_pending", trigger: { kind, by: me, evidence: String(b.evidence), at: iso(0) }, challenge_until: iso(d.challenge_days), next_due_at: null });
    note("trigger", { kind });
    return done();
  }
  if (what === "POST /beneficiaries") { d.beneficiaries = [...d.beneficiaries.filter((x) => x.user_id !== b.user_id), { ...receives(String(b.user_id), String(b.licence_ref ?? "")), active_until: (b.active_until as string) ?? null }]; note("beneficiary_set", { user_id: b.user_id }); return done(); }
  if (what.startsWith("DELETE /beneficiaries/")) { d.beneficiaries = d.beneficiaries.filter((x) => x.user_id !== m[2]!.split("/")[2]); note("licence_ended"); return done(); }
  if (what === "PUT /agents") { setAgents(d, body as DepositBody); note("agents_changed"); return done(); }
  if (what === "POST /versions") {
    const x = body as DepositBody;
    Object.assign(d, { version: d.version + 1, artifact_sha256: x.artifact_sha256, has_copy: !!x.ciphertext_b64, mode: x.shares ? "threshold" : "server", can_resplit: !x.shares || !!x.owner_envelope, last_heartbeat_at: iso(0), next_due_at: iso(d.heartbeat_days) });
    setAgents(d, x);
    note("new_version");
    return done();
  }
  if (what === "GET /my-share") {
    const mine = keyOf(me);
    const envelope = mine ? (await material(d, mine)).pieces.find((p) => p.contact_id === me)!.envelope : (await material(d, (await mockPerson("nobody")).publicKeyB64)).pieces[0]!.envelope;
    return ok({ envelope, share_ref: d.ref, key_changed: false, recipients: await Promise.all(d.beneficiaries.map(async (r) => {
      const public_key = r.user_id === NO_KEY ? null : (await mockPerson(r.user_id)).publicKeyB64;
      return { user_id: r.user_id, public_key, fingerprint: public_key && fingerprint(public_key), handed_over: !!d.given[me]?.includes(r.user_id) };
    })) });
  }
  if (what === "POST /approve-release") {
    const shares = (b.shares ?? []) as ShareBody[];
    if (d.mode === "threshold" && !shares.length) return no(400, "pass your key piece on to at least one recipient");
    d.given[me] = [...(d.given[me] ?? []), ...shares.map((s) => s.user_id)];
    d.agents.forEach((a) => { if (a.user_id === me) a.approved = true; });
    note("agent_approved");
    if (d.agents.filter((a) => a.approved).length >= d.k) Object.assign(d, { state: "released", released_at: iso(0) });
    return done();
  }
  if (what === "POST /approve-release/withdraw") { delete d.given[me]; d.agents.forEach((a) => { if (a.user_id === me) a.approved = false; }); note("approval_withdrawn"); return done(); }
  if (what === "GET /key" || what === "GET /copy") {
    const mine = keyOf(me);
    if (!mine) return ok({ mode: d.mode, k: d.k, version: d.version, artifact_sha256: d.artifact_sha256, ciphertext_location: {}, has_copy: true, share_ref: d.ref, shares_ready: 0, shares: [] });
    const x = await material(d, mine);
    if (what === "GET /copy") return ok({ ciphertext_b64: x.copy, artifact_sha256: x.sha256 });
    return ok({ mode: d.mode, k: d.k, version: d.version, artifact_sha256: x.sha256, ciphertext_location: {}, has_copy: true, share_ref: d.ref, shares_ready: d.k, shares: x.pieces.slice(0, d.k).map((p) => p.envelope) });
  }
  return no(404, `Mock: no route for ${method} ${path}`);
}
