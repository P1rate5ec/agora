/** Mock of the Over My Shoulder routes (overmyshoulder/router.py): one ping to answer, one request of my own. */
import type { HelperProfile, HelpRequest } from "../overmyshoulder";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });

const NOTICES = {
  privacy: "Do not show patient data or anything identifying a person on camera.",
  unpublished: "Unpublished results you show are shared at your own choice; the helper is not bound by an NDA unless you agree one.",
  recording: "Recording is off. It can only be turned on if both of you consent.",
};

function base(id: string, over: Partial<HelpRequest>): HelpRequest {
  return { id, state: "dispatching", instrument: "Confocal microscope", problem: "Laser line drops out at 488 nm", urgency: "normal",
    wave: 1, role: "requester", requester_id: "u_ada", helper_id: null, requester_name: "Ada Okafor", helper_name: null,
    helper_rating: null, rated: false, my_ping: null, my_camera_ack: false, my_recording_consent: false, recording_allowed: false,
    fallback: {}, notices: NOTICES, created_at: "2026-12-04T10:00:00Z", ...over };
}
const fresh = () => ({
  mine: [base("oms_1", { state: "matched", helper_id: "u_lin", helper_name: "Lin Haoran", helper_rating: 4.6 })] as HelpRequest[],
  pings: [base("oms_2", { instrument: "Flow cytometer", problem: "Events drop to zero after a few seconds", urgency: "high",
    role: "pinged", requester_id: null, requester_name: null, ping_status: "pinged", my_ping: "pinged" })] as HelpRequest[],
  helped: [] as HelpRequest[],
  helper: null as HelperProfile | null,
});
let s = fresh();
export function resetOvermyshoulder(): void {
  s = fresh();
}

export function overmyshoulderMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/overmyshoulder/")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  const p = path.slice("/overmyshoulder".length);
  if (method === "GET") {
    if (p === "/notices") return ok(NOTICES);
    if (p === "/helper") return s.helper ? ok(s.helper) : err(404, "not registered as a helper");
    if (p === "/requests/mine") return ok(s.mine);
    if (p === "/pings") return ok(s.pings);
    if (p === "/helped") return ok(s.helped);
  }
  if (p === "/helper" && method === "PUT") {
    s.helper = { instruments: [], on_call: false, on_call_until: null, sessions: 0, rating: null, ...s.helper,
      ...(b as Pick<HelperProfile, "skills_text" | "languages" | "timezone" | "windows" | "active">) };
    return ok(s.helper);
  }
  if (p === "/helper" && method === "DELETE") { s.helper = null; return ok(undefined); }
  if (p === "/helper/on-call") {
    if (!s.helper) return err(404, "register as a helper first");
    const m = Number(b.minutes);
    s.helper = { ...s.helper, on_call: m > 0, on_call_until: m > 0 ? new Date(Date.now() + m * 60_000).toISOString() : null };
    return ok(s.helper);
  }
  if (p === "/requests" && method === "POST") {
    const made = base(`oms_${s.mine.length + 10}`, { instrument: String(b.instrument), problem: String(b.problem),
      urgency: b.urgency as HelpRequest["urgency"], created_at: new Date().toISOString() });
    s.mine = [made, ...s.mine];
    return ok(made);
  }
  const m = /^\/requests\/([^/]+)\/(.+)$/.exec(p);
  if (!m) return { hit: false };
  const [, id, action] = m;
  const row = [...s.mine, ...s.pings, ...s.helped].find((r) => r.id === id);
  if (!row) return err(404, "request not found");
  switch (action) {
    case "accept":
      Object.assign(row, { state: "matched", role: "helper", helper_id: "u_ada", helper_name: "Ada Okafor", requester_id: "u_sofia",
        requester_name: "Sofia Reyes", ping_status: "accepted", my_camera_ack: true });
      return ok(row);
    case "decline": case "leave": s.pings = s.pings.filter((r) => r.id !== id); return ok({});
    case "camera-notice": row.my_camera_ack = true; return ok(row);
    case "session": return row.my_camera_ack ? ok({ url: "https://meet.jit.si/agora-mock-session" }) : err(409, "Agree to the on-camera notice first.");
    case "recording-consent": row.my_recording_consent = b.consent === true; return ok({ recording_allowed: false });
    case "complete":
      row.state = "completed";
      s.pings = s.pings.filter((r) => r.id !== id);
      if (row.role === "helper") s.helped = [row, ...s.helped];
      return ok(row);
    case "cancel": row.state = "cancelled"; return ok(row);
    case "no-show": Object.assign(row, { state: "dispatching", helper_id: null, helper_name: null, my_camera_ack: false }); return ok(row);
    case "rate": row.rated = true; return ok({ rated: true, thanks: b.give_assist ? "sent" : null });
    case "report": return ok({ reported: true });
    case "fallback/secondopinion": row.fallback = { secondopinion: "so_mock" }; row.state = "cancelled"; return ok({ id: "so_mock" });
    default: return { hit: false };
  }
}
