/** Mock of services/agora/modules/waitlist/router.py (public routes). Open by default here so the form can be tried;
 * the real API is closed by default (AGORA_WAITLIST_OPEN). Tests: setMockWaitlist({ open: false }), mockWaitlistTokens(). */
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });

const VERSION = "waitlist-2026-12-09";
const SENDER = "Agora (sender details not set: development only)";
const FIELDS: [string, string, string][] = [
  ["agriculture_biology", "Agricultural and biological sciences", "Sciences agricoles et biologiques"],
  ["arts_humanities", "Arts and humanities", "Arts et sciences humaines"],
  ["computer_science", "Computer science", "Informatique"],
  ["mathematics", "Mathematics and statistics", "Mathématiques et statistique"],
  ["physics_astronomy", "Physics and astronomy", "Physique et astronomie"],
  ["social_sciences", "Social sciences", "Sciences sociales"],
  ["other", "Another field", "Un autre domaine"],
];

interface Entry { email: string; status: "pending" | "confirmed"; confirm: string; unsub: string }
type Sending = "normal" | "slowed" | "paused" | "full";
let state: { open: boolean; fail: number; sending: Sending } = { open: true, fail: 0, sending: "normal" };
let entries: Entry[] = [];
let n = 0;
export function resetWaitlist(): void {
  state = { open: true, fail: 0, sending: "normal" };
  entries = [];
}
/** `fail`: the next N joins answer 500 (tests of the error and retry states). */
export function setMockWaitlist(s: Partial<typeof state>): void {
  state = { ...state, ...s };
}
/** The links the confirmation e-mail would carry, newest first (tests). */
export function mockWaitlistTokens(): { confirm: string; unsubscribe: string }[] {
  return entries.map((e) => ({ confirm: e.confirm, unsubscribe: e.unsub })).reverse();
}

const statusBody = () => ({
  open: state.open,
  sending: state.sending,
  consent: { version: VERSION, text: {
    en: `Yes, ${SENDER} may e-mail me at this address about Agora: one message to confirm it, then news about Agora opening and an invitation to join. I can unsubscribe at any time with the link in every e-mail.`,
    fr: `Oui, ${SENDER} peut m’écrire à cette adresse au sujet d’Agora : un message pour la confirmer, puis des nouvelles de l’ouverture d’Agora et une invitation à le rejoindre. Je peux me désabonner en tout temps avec le lien présent dans chaque courriel.`,
  } },
  sender: { name: "", address: "", contact: "/contact" },
  fields: FIELDS.map(([key, en, fr]) => ({ key, label: { en, fr } })),
  field_other_max: 60,
  pending_days: 14,
});

const limits = () => ({ state: state.sending, reason: ({ normal: null, slowed: "hourly_budget", paused: "held_by_staff", full: "long_queue" } as const)[state.sending], until: null,
  queued: 1, queue_limit: 2100, oldest_queued_at: null, sent_today: 4, daily_budget: 300, sent_this_hour: 2, hourly_budget: 50, refused_today: 0, refusals_limit: 20 });

export function waitlistMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/waitlist/")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  if (method === "GET" && path === "/waitlist/status") return ok(statusBody());
  if (method === "GET" && path === "/waitlist/admin/summary") {
    return ok({ open: state.open, open_setting: true, problems: [], email: "fake", confirmed: 3, confirmed_by_field: { physics: 2, chemistry: 1, biology: 0 },
      pending: 1, join_requests: 5, removed: { unsubscribed: 1, expired: 0, send_failed: 0, send_refused: 0, erased: 0 },
      sending: { deferred_total: 0, consecutive_deferrals: 0, maybe_sent_deleted: 0, refused_deleted: 0, in_flight: 0, last_failure_at: null, next_attempt_at: null, limits: limits() } });
  }
  if (method === "POST" && path === "/waitlist/admin/export") {
    if (String(b["reason"] ?? "").length < 10) return err(422, "reason too short");
    return ok({ items: [{ email: "reader@example.org", field: "physics", field_other: null, lang: "en", consent_version: VERSION,
      consent_text: "I agree to get one e-mail when Agora opens.", consented_at: "2026-12-10T10:00:00+00:00", confirmed_at: "2026-12-10T10:05:00+00:00",
      unsubscribe_url: "https://app.example/waitlist/unsubscribe#token=abc" }] });
  }
  if (method === "POST" && path === "/waitlist/admin/sending") {
    if (String(b["reason"] ?? "").length < 10) return err(422, "reason too short");
    state.sending = b["held"] ? "paused" : "normal";
    return ok(limits());
  }
  if (method === "POST" && path === "/waitlist/admin/erase") {
    if (String(b["reason"] ?? "").length < 10) return err(422, "reason too short");
    return ok({ removed: String(b["email"] ?? "").toLowerCase() === "reader@example.org" });
  }
  if (method === "POST" && path === "/waitlist/join") {
    if (!state.open) return err(403, "The waitlist is not open yet.");
    if (state.sending === "full") return err(503, "The waitlist cannot take more sign-ups right now. Please try again later.");
    if (state.fail > 0) { state.fail -= 1; return err(500, "Agora had a problem on its side. Try again in a moment."); }
    const email = String(b.email ?? "").trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(email)) return err(422, "Email: enter a valid e-mail address");
    if (b.consent !== true) return err(422, "Tick the box to agree to receive these e-mails.");
    if (b.consent_version !== VERSION) return err(409, "The wording of the consent changed. Reload the page and try again.");
    if (!FIELDS.some(([k]) => k === b.field)) return err(422, "Choose a field of research.");
    if (!entries.some((e) => e.email === email)) {
      n += 1;
      entries.push({ email, status: "pending", confirm: `c${n}tok`, unsub: `e${n}.sig` });
    }
    return ok({ status: "check_inbox", sending: state.sending });
  }
  if (method === "POST" && path === "/waitlist/confirm") {
    const e = entries.find((x) => x.confirm === b.token);
    if (!e) return err(400, "This confirmation link is not valid or has expired. You can join the waitlist again.");
    e.status = "confirmed";
    return ok({ status: "confirmed" });
  }
  if (method === "POST" && path === "/waitlist/unsubscribe") {
    if (!/^e\d+\.sig$/.test(String(b.token ?? ""))) return err(400, "This unsubscribe link is not valid. Copy the whole link from the e-mail, or contact us.");
    entries = entries.filter((x) => x.unsub !== b.token);
    return ok({ status: "removed" });
  }
  return err(404, "Not found");
}
