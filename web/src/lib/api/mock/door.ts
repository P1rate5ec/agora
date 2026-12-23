/** Mock of joining Agora: the admission state, invite codes, accepted terms, and the staff invite screen. By default the
 * door is open and the fixture member is in. `?mockDoor=invite_only|paused|full` (sticky for this tab, `off` clears)
 * makes the fixture person someone who is not a member yet, so each screen can be looked at; `?mockTerms=changed`
 * shows the "terms changed" notice. Any well-formed code works, except one that starts with 00000. */
import { ApiError } from "../http";
import type { DoorState } from "../admission";
import type { Invite, InviteStatus } from "../invitesAdmin";
import { normaliseCode } from "@/lib/auth/invite";

const VERSION = "terms-2026-12-12_privacy-2026-12-12";
const DETAIL: Record<string, [number, string]> = {
  invite_required: [403, "Agora is invite-only for now. Enter your invite code, or join the waitlist."],
  invite_invalid: [403, "This invite does not work. It may have expired or been used already. Check the code, or ask for a new invite."],
  paused: [403, "Agora is not taking new members right now. Your invite, if you have one, is not used up. Please try again later."],
  full: [403, "Agora is full right now. Your invite, if you have one, is not used up. Please try again later."],
  terms_required: [409, "Accept the Terms and the Privacy policy to continue."],
};
const refuse = (code: string): never => {
  const [status, detail] = DETAIL[code]!;
  throw new ApiError(status, detail, detail, { detail, code });
};
const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
const seed = () => ({
  door: null as DoorState | null, admitted: false, termsAt: ago(3) as string | null, termsBefore: true,
  eligible: { mathematics: 6, physics_astronomy: 3, computer_science: 2 } as Record<string, number>,
  invites: [
    { id: "iv_1", kind: "email", address: "ma…@example.org", status: "joined", created_at: ago(9), sent_at: ago(9), expires_at: ago(-5), joined_at: ago(8) },
    { id: "iv_2", kind: "email", address: "no…@example.org", status: "expired", created_at: ago(20), sent_at: ago(20), expires_at: ago(6), joined_at: null },
    { id: "iv_3", kind: "email", address: "li…@example.org", status: "invited", created_at: ago(2), sent_at: ago(2), expires_at: ago(-12), joined_at: null },
    { id: "iv_4", kind: "link", address: null, status: "invited", created_at: ago(1), sent_at: null, expires_at: ago(-13), joined_at: null },
  ] as Invite[],
});
let st = seed();
let n = 0;
export function resetDoor(): void { st = seed(); n = 0; }
/** Tests: put the fixture person outside (`door`), or ask for the terms again (`termsAt: null`). */
export function setMockDoor(s: Partial<ReturnType<typeof seed>>): void { st = { ...st, ...s }; }

function fromUrl(key: string, param: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    const asked = new URLSearchParams(window.location.search).get(param);
    if (asked === "off") window.sessionStorage.removeItem(key);
    else if (asked) window.sessionStorage.setItem(key, asked);
    return window.sessionStorage.getItem(key);
  } catch { return null; }
}
function door(): DoorState | null {
  if (st.door) return st.door;
  const v = fromUrl("agora.mockDoor", "mockDoor");
  return v === "invite_only" || v === "paused" || v === "full" ? v : null;
}
const outside = () => door() !== null && !st.admitted;
const terms = () => {
  const asked = st.termsAt === null || outside() || (fromUrl("agora.mockTerms", "mockTerms") === "changed" && st.termsBefore);
  return { version: VERSION, accepted_at: asked ? null : st.termsAt, needs_acceptance: asked, accepted_before: !outside(), required: true };
};

/** `GET /account/me` with the joining fields added (and the age check undone for someone still outside). */
export function withDoor<T extends object>(me: T): T {
  return { ...me, ...(outside() ? { age_checked: false, adult_confirmed: false } : {}),
    admission: { admitted: !outside(), state: outside() ? door()! : "open" }, terms: terms() };
}
/** Called by the mock age check before it looks at the date; `admit` after the date passed. */
export function doorCheck(body: { invite_code?: string; terms_version?: string }): void {
  if (!outside()) return;
  const d = door()!;
  if (d === "paused" || d === "full") refuse(d);
  if (d === "invite_only") {
    if (!body.invite_code) refuse("invite_required");
    if (!usable(body.invite_code!)) refuse("invite_invalid");
  }
  if (!body.terms_version) refuse("terms_required");
}
export function admit(): void { st.admitted = true; st.termsAt = new Date().toISOString(); st.termsBefore = false; }
const usable = (code: string) => { const c = normaliseCode(code); return c !== "" && !c.startsWith("AGORA-00000"); };

type Res = { hit: false } | { hit: true; out: unknown };
const ok = (out: unknown): Res => ({ hit: true, out });

function admin(method: string, path: string, b: Record<string, unknown>, query: Record<string, unknown>): Res {
  const eligible = (f: unknown) => Object.entries(st.eligible).filter(([k]) => !f || k === f).reduce((a, [, v]) => a + v, 0);
  const add = (i: Partial<Invite>): Invite => {
    const inv: Invite = { id: `iv_new${++n}`, kind: "email", address: null, status: "waiting", created_at: new Date().toISOString(), sent_at: null, expires_at: null, joined_at: null, ...i };
    st.invites = [inv, ...st.invites];
    return inv;
  };
  if (path.endsWith("/invites") && method === "GET") {
    const counts = Object.fromEntries((["invited", "joined", "expired", "waiting", "unsure", "refused", "revoked"] as InviteStatus[])
      .map((s) => [s, st.invites.filter((i) => i.status === s).length]));
    return ok({ counts, eligible_by_field: st.eligible, problems: [], email: "fake", held: null, invite_days: 14, max_batch: 500,
      admission: { mode: "invite", state: "invite_only", paused_by_switch: false, switch: "signups", member_limit: 50, members: 41, places_left: 9, problems: [] },
      items: st.invites.filter((i) => !query.status || i.status === query.status) });
  }
  if (path.endsWith("/preview")) {
    return ok({ eligible: eligible(b.field), will_invite: Math.min(eligible(b.field), Number(b.count)), open_invites: 2, places_left: 9 });
  }
  if (path.endsWith("/batch")) {
    let left = Math.min(eligible(b.field), Number(b.count));
    const queued = left;
    for (const k of Object.keys(st.eligible)) if (!b.field || k === b.field) { const take = Math.min(left, st.eligible[k]!); st.eligible[k]! -= take; left -= take; }
    for (let i = 0; i < queued; i += 1) add({ address: `p${i}…@example.org` });
    return ok({ queued });
  }
  if (path.endsWith("/one")) {
    if (String(b.email).toLowerCase() !== "reader@example.org") {
      throw new ApiError(404, "This is not a confirmed waitlist address, so Agora may not e-mail it. Make an invite link instead and hand it over yourself.");
    }
    const old = st.invites.find((i) => i.address === "re…@example.org");
    return ok(old ? { result: "already", invite: old } : { result: "queued", invite: add({ address: "re…@example.org" }) });
  }
  if (path.endsWith("/link")) {
    const code = "AGORA-7K2MQ-9XW4T-B3HDR-5NVPC";
    return ok({ code, url: `https://app.example/invite#code=${code}`, invite: add({ kind: "link", status: "invited", expires_at: ago(-14) }) });
  }
  const m = /\/invites\/([^/]+)\/(resend|revoke)$/.exec(path);
  const inv = m && st.invites.find((i) => i.id === m[1]);
  if (!m || !inv) throw new ApiError(404, "This invite does not exist.");
  inv.status = m[2] === "resend" ? "waiting" : "revoked";
  return ok(inv);
}

export function doorMock(method: string, path: string, body: unknown, query: Record<string, unknown> = {}): Res {
  const b = (body ?? {}) as Record<string, unknown>;
  if (method === "GET" && path === "/account/admission") return ok({ state: door() ?? "open" });
  if (method === "POST" && path === "/account/terms/accept") {
    st.termsAt = new Date().toISOString();
    st.termsBefore = false;
    return ok(terms());
  }
  if (method === "POST" && path === "/waitlist/invites/check") {
    const d = door();
    return ok({ status: d === "paused" || d === "full" ? d : usable(String(b.code ?? "")) ? "ready" : "invalid" });
  }
  return path.startsWith("/waitlist/admin/invites") ? admin(method, path, b, query) : { hit: false };
}
