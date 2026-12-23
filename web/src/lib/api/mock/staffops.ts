/** Mock of the launch-core staff operations: account/admin_routes.py, staffaudit/router.py, tripwire/router.py,
 * bridge/router.py, reconcile/router.py, governance/router.py, questions/router.py (staff) and /admin/health. */
type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();

const seed = () => ({
  provisioning: [
    { user_id: "u_new1", chat: "failed", feed: "ok", attempts: 6, error: "ReadTimeout", last_attempt_at: ago(0.2) },
    { user_id: "u_new2", chat: "ok", feed: "failed", attempts: 2, error: "ConnectError", last_attempt_at: ago(0.2) },
  ],
  erasures: [
    { erasure_id: "er_1", user_id: "u_gone1", source: "self", status: "in_progress", phase: "deleting_with_errors", requested_at: ago(30), completed_at: null, steps_total: 9, steps_done: 7,
      steps: [{ step: "profile", kind: "local", status: "done" }, { step: "feed_account", kind: "remote", status: "pending", attempts: 10, outbox_status: "dead", outbox_error: "ReadTimeout" },
        { step: "files", kind: "remote", status: "failed", attempts: 3, error: "ConnectError" }] },
    { erasure_id: "er_2", user_id: "u_gone2", source: "self", status: "complete", phase: "complete", requested_at: ago(80), completed_at: ago(79), steps_total: 9, steps_done: 9, steps: [] },
  ],
  engines: { chat: { state: "in_sync" }, feed: { state: "dead", attempts: 10, error: "ReadTimeout" }, in_sync: false } as Obj,
  dead: [{ id: "ob_1", kind: "notify.push" }, { id: "ob_2", kind: "notify.push" }, { id: "ob_3", kind: "payments.payout" }],
  chat: { status: "open", ok: false, problems: ["can_invite_users_by_email"], warnings: [], applied: [] } as Obj,
  switches: ["agents", "execution", "exports", "payments", "agent_grants", "signups"].map((name) => ({ name, on: false, db_on: false, env_forced: false, reason: "", set_by: "", set_at: null as string | null })),
  traps: [{ id: "ht_0", kind: "api_key", prefix: "mock0", placement: "example", created_by: "u_mod2", created_at: ago(300), active: true }] as Obj[],
  requests: [{ id: "bg_1", requester_id: "u_mod2", requester_role: "moderator", action: "moderation.view_message", subject_user_ids: ["u_lin"], resource_type: "chat_message", resource_id: "m_42",
    reason: "Two reports say this message threatens someone.", status: "pending", approver_id: null, expires_at: new Date(Date.now() + 1_500_000).toISOString() }] as Obj[],
  forum: {} as Record<string, string>,
});
let st = seed();
let n = 0;
export function resetStaffops(): void { st = seed(); n = 0; }

export function staffopsMock(method: string, path: string, body: unknown, me: string, query: Obj = {}): Res {
  const b = (body ?? {}) as Obj;
  const is = (m: string, p: string) => method === m && path === p;
  const at = (m: string, re: RegExp) => (method === m ? re.exec(path)?.slice(1).map(decodeURIComponent) : undefined);
  let m: string[] | undefined;

  if (is("GET", "/account/admin/provisioning")) return ok({ total: st.provisioning.length, items: st.provisioning });
  if (is("POST", "/account/admin/provisioning/retry")) { const k = st.provisioning.length; st.provisioning = []; return ok({ retried: k }); }
  if ((m = at("POST", /^\/account\/admin\/provisioning\/([^/]+)\/retry$/))) {
    const r = st.provisioning.find((x) => x.user_id === m![0]);
    if (!r) return err(404, "user not found");
    st.provisioning = st.provisioning.filter((x) => x !== r);
    return ok({ ...r, chat: "ok", feed: "ok", error: "" });
  }
  if (is("GET", "/account/admin/erasures")) return ok(st.erasures.filter((x) => x.status === (query.status ?? "in_progress")));
  if ((m = at("POST", /^\/account\/admin\/erasures\/([^/]+)\/retry$/))) {
    const r = st.erasures.find((x) => x.erasure_id === m![0]);
    if (!r) return err(404, "erasure not found");
    return ok(Object.assign(r, { status: "complete", phase: "complete", steps_done: r.steps_total, steps: [], completed_at: new Date().toISOString() }));
  }
  if (at("GET", /^\/account\/admin\/users\/([^/]+)\/engines$/)) return ok(st.engines);
  if (at("POST", /^\/account\/admin\/users\/([^/]+)\/engines\/resync$/)) return ok((st.engines = { chat: { state: "in_sync" }, feed: { state: "in_sync" }, in_sync: true }));
  if ((m = at("POST", /^\/account\/admin\/users\/([^/]+)\/age-check\/reset$/))) return m[0] === me ? err(403, "staff cannot reset their own age check") : ok({ user_id: m[0], age_checked: false });

  if (is("GET", "/staffaudit/outbox/dead/items")) {
    const kind = String(query.kind ?? "");
    return ok({ kind, replayable: !kind.startsWith("payments."), items: st.dead.filter((x) => x.kind === kind).map((x) => ({ id: x.id, created_at: ago(5), attempts: 10, error: "ReadTimeout" })) });
  }
  if ((m = at("POST", /^\/staffaudit\/outbox\/dead\/([^/]+)\/replay$/))) {
    const r = st.dead.find((x) => x.id === m![0]);
    if (!r) return err(404, "not found");
    st.dead = st.dead.filter((x) => x !== r);
    return ok({ id: r.id, status: "pending" });
  }
  if (is("GET", "/notifications/mail-health")) return ok({ relay: "smtp", ok: true, retrying: 0, oldest_retrying_at: null, failed_7d: 0, last_error: "", last_error_at: null });
  if (is("GET", "/staffaudit/safety-checks")) return ok({ since: ago(48), scope: "process", total: 3, checks: [{ check: "moderation.is_blocked", count: 3, first_at: ago(20), last_at: ago(2) }] });
  if (is("GET", "/staffaudit/log")) return ok([
    { id: "sa_2", at: ago(1), staff_user_id: me, role: "moderator", action: "moderation.resolve", subject_user_ids: ["u_lin"], resource_type: "report", resource_id: "rep_1", reason: "Spam links", break_glass_id: null },
    { id: "sa_1", at: ago(3), staff_user_id: "u_mod2", role: "admin", action: "account.engines_view", subject_user_ids: ["u_ada"], resource_type: "user", resource_id: "u_ada", reason: "", break_glass_id: null }]);
  if (is("GET", "/staffaudit/break-glass")) return ok(st.requests.filter((r) => r.status === "pending" && r.requester_id !== me));
  if (is("POST", "/staffaudit/break-glass")) {
    const r = { id: `bg_n${++n}`, requester_id: me, requester_role: "moderator", status: "pending", approver_id: null, expires_at: new Date(Date.now() + 1_800_000).toISOString(), ...b };
    st.requests = [...st.requests, r];
    return ok(r);
  }
  if ((m = at("POST", /^\/staffaudit\/break-glass\/([^/]+)\/(approve|deny)$/))) {
    const r = st.requests.find((x) => x.id === m![0]);
    return r ? ok(Object.assign(r, { status: m[1] === "approve" ? "approved" : "denied", approver_id: me })) : err(404, "request not found");
  }

  if (is("POST", "/reconcile/run")) return ok({ groups: 3, blocks: 1 });
  if (is("POST", "/governance/admin/close-due")) return ok({ closed: 1 });
  if (is("GET", "/bridge/chat-safety")) return ok(st.chat);
  if (is("POST", "/bridge/chat-safety/apply")) return ok((st.chat = { status: "ok", ok: true, problems: [], warnings: [], applied: ["can_invite_users_by_email"] }));
  if (is("GET", "/admin/release")) return ok({ commit_sha: "0000000", env: "mock", mode: "launch", payments_activated: false, enabled: ["account", "groups"], modules: [{ name: "account", channel: "core", running: true, reason: "" },
    { name: "groups", channel: "core", running: true, reason: "" }, { name: "vault", channel: "off", running: false, reason: "not in this release" }], failed_modules: {}, known_blockers: [], problems: [], warnings: [] });

  if (is("GET", "/tripwire/switches")) return ok(st.switches);
  if ((m = at("PUT", /^\/tripwire\/switches\/([^/]+)$/))) {
    const s = st.switches.find((x) => x.name === m![0]);
    return s ? ok(Object.assign(s, { on: !!b.on, db_on: !!b.on, reason: String(b.reason ?? ""), set_by: me, set_at: new Date().toISOString() })) : err(404, "unknown switch");
  }
  if (is("GET", "/tripwire/hits")) return ok([]);
  if (is("GET", "/tripwire/honeytokens")) return ok(st.traps);
  if (is("POST", "/tripwire/honeytokens")) {
    const t = { id: `ht_${++n}`, kind: b.kind, prefix: "mock", placement: b.placement, created_by: me, created_at: new Date().toISOString(), active: true };
    st.traps = [t, ...st.traps];
    return ok({ ...t, secret: "mock-secret-shown-once", notice: "" });
  }
  if ((m = at("POST", /^\/tripwire\/honeytokens\/([^/]+)\/retire$/))) {
    const t = st.traps.find((x) => x.id === m![0]);
    return t ? ok(Object.assign(t, { active: false })) : err(404, "not found");
  }
  if ((m = at("PUT", /^\/tripwire\/decoy-groups\/([^/]+)$/))) return ok({ group_id: m[0], label: b.label ?? "" });
  if ((m = at("DELETE", /^\/tripwire\/decoy-groups\/([^/]+)$/))) return ok({ group_id: m[0], removed: true });

  if ((m = at("GET", /^\/questions\/staff\/(question|post)\/([^/]+)$/))) {
    const why = st.forum[m[1]!] ?? "";
    return ok({ id: m[1], kind: m[0], status: why ? "removed" : m[0] === "question" ? "open" : "visible", author_id: "u_lin", anonymous: false, title: m[0] === "question" ? "Reported question" : undefined,
      body: "The text a member reported.", removed_reason: why });
  }
  if ((m = at("POST", /^\/questions\/staff\/(question|post)\/([^/]+)$/))) {
    st.forum[m[1]!] = b.removed ? String(b.reason) : "";
    return ok({ id: m[1], status: b.removed ? "removed" : "open", author_id: "u_lin" });
  }
  if ((m = at("POST", /^\/reputation\/awards\/([^/]+)\/revoke$/))) return ok({ id: m[0], revoked: true, giver_id: "u_ada", receiver_id: "u_lin" });
  if ((m = at("POST", /^\/reputation\/admin\/users\/([^/]+)\/bombadil-nod$/))) return ok({ user_id: m[0], bombadil_nod: !!b.value });
  return { hit: false };
}
