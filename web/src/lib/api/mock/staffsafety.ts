/** Mock of moderation/staff_routes.py: the emergency freeze and kept evidence. */
type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const inDays = (d: number) => new Date(Date.now() + d * 86_400_000).toISOString();

const seed = () => ({
  freeze: { allowed: true, who: "moderator", hours: 72, left_today: 5 },
  frozen: [] as string[],
  evidence: [{ id: "ev_1", report_id: "rep_1", kind: "feed_status", target_id: "s9", user_id: "u_lin", trigger: "content_removed", item_state: "kept",
    created_at: inDays(-2), expires_at: inDays(28), extended: false }] as Obj[],
});
let st = seed();
export function resetStaffSafety(): void { st = seed(); }
export function setMockFreeze(status: Partial<ReturnType<typeof seed>["freeze"]>): void { st.freeze = { ...st.freeze, ...status }; }

export function staffSafetyMock(method: string, path: string, body: unknown): Res {
  const b = (body ?? {}) as Obj;
  let m: RegExpExecArray | null;
  if (method === "GET" && path === "/moderation/freeze") return ok(st.freeze);
  if (method === "POST" && (m = /^\/moderation\/users\/([^/]+)\/freeze$/.exec(path))) {
    if (st.frozen.includes(m[1]!)) return err(409, "this account is already closed or frozen");
    st.frozen.push(m[1]!);
    st.freeze.left_today -= 1;
    return ok({ user_id: m[1], status: "frozen", until: inDays(3), content: "hidden", report_id: "rep_frz" });
  }
  if (method === "POST" && (m = /^\/moderation\/users\/([^/]+)\/unfreeze$/.exec(path))) {
    if (!st.frozen.includes(m[1]!)) return err(409, "this account is not frozen");
    st.frozen = st.frozen.filter((x) => x !== m![1]);
    return ok({ user_id: m[1], status: "active" });
  }
  if (method === "POST" && (m = /^\/moderation\/queue\/([^/]+)\/keep$/.exec(path))) {
    const row = { ...seed().evidence[0], id: `ev_${st.evidence.length + 1}`, report_id: m[1], trigger: "moderator" };
    st.evidence.push(row);
    return ok(row);
  }
  if (method === "GET" && path === "/moderation/evidence") return ok(st.evidence);
  if (method === "POST" && (m = /^\/moderation\/evidence\/([^/]+)\/(read|extend)$/.exec(path))) {
    const row = st.evidence.find((x) => x.id === m![1]);
    if (!row) return err(404, "evidence not found");
    if (m[2] === "extend") return ok(Object.assign(row, { expires_at: inDays(Number(b.days)), extended: true }));
    return ok({ ...row, record: { report: { reason: "violence", details: "please look", reported_at: inDays(-3) },
      account: { user_id: "u_lin", name: "Lin Haoran", email: "lin@example.org" }, item: { text: "Example of a reported post" } } });
  }
  return { hit: false };
}
