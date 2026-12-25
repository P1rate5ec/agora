/** Mock of services/agora/modules/coldread. The 60 seconds run on a clock here too, so a reload of the page (the mock
 * lives in the page) starts over, but leaving and coming back to the screen does not.
 * Tests: setMockColdread({ aiReady, openedSecondsAgo }) changes the server state. */
import type { Answers, Invitation, Read, Reading, ReaderStatus, Submission } from "../coldread";

type Body = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const H = 3600_000;
const at = (h: number) => new Date(Date.now() + h * H).toISOString();
const QUESTIONS: Answers = { about: "What is this about?", found: "What did they find?", matters: "Why does it matter?", confused: "What confused you?" };
const NOTICE = "This is an unpublished abstract shared in confidence. Do not copy, share, screenshot or discuss it. You will see it once, for 60 seconds.";

interface MInvite { id: string; status: string; opened: number }
let me: ReaderStatus;
let invites: MInvite[] = [];
let subs: Submission[] = [];
let n = 0;

const reading = (id: string, label: string, understood: Answers, x: Partial<Reading> = {}): Reading => ({
  id, label, ai: false, understood, helpful: null, can_thank_by_name: false, terms_used: ["nitrogen", "seedlings"], terms_missed: ["shade", "networks"], ...x });

export function resetColdread(): void {
  n = 0;
  me = { volunteer: true, reads_given: 2, helpful_reads: 1, readers_next: 4, reads_left_today: 5, ai_ready: true, ai_opted_in: true };
  invites = [{ id: "cra_1", status: "invited", opened: 0 }];
  subs = [{ id: "crs_1", title: "Soil fungi route nitrogen to seedlings", target: "outside_field", target_field: null, status: "open", seal_id: "seal_1",
    abstract: "We show that fungal networks preferentially route nitrogen to seedlings growing in shade. Using labelled nitrogen in 48 pots, we traced how much of it reached each plant. "
      + "Shaded seedlings received twice as much as seedlings in full light, and the effect disappeared when the networks were cut.",
    readers_wanted: 4, pending_readers: 1, created_at: at(-30), open_until: at(14 * 24 - 30),
    readings: [
      reading("crr_1", "Reader 1", { about: "How fungi in soil pass nitrogen between plants.", found: "Small plants get more nitrogen than big ones.", matters: "It could change how forests are replanted.", confused: "I did not get what was cut, or why." }, { can_thank_by_name: true }),
      reading("crr_2", "Reader 2", { about: "Nitrogen and seedlings.", found: "The fungi help weak seedlings.", matters: "Not sure. Maybe for farming?", confused: "Whether this was in a forest or in pots." }, { terms_used: ["seedlings", "nitrogen"], terms_missed: ["shade", "pots", "networks"] }),
    ],
    terms_missed_by_all: ["shade", "networks"], comparison: null, comparison_by: null, opened_by: 3, max_opens: 6 }];
}
resetColdread();
export function setMockColdread(o: { aiReady?: boolean; aiOptedIn?: boolean; volunteer?: boolean; openedSecondsAgo?: number }): void {
  if (o.aiReady !== undefined) me.ai_ready = o.aiReady;
  if (o.aiOptedIn !== undefined) me.ai_opted_in = o.aiOptedIn;
  if (o.volunteer !== undefined) me.volunteer = o.volunteer;
  if (o.openedSecondsAgo !== undefined) invites = [{ id: "cra_1", status: "opened", opened: Date.now() - o.openedSecondsAgo * 1000 }];
}

const left = (a: MInvite) => Math.max(0, Math.round((a.opened + 60_000 - Date.now()) / 1000));
const read = (a: MInvite): Read => {
  const s = left(a);
  return { assignment_id: a.id, status: a.status, notice: NOTICE, questions: QUESTIONS, window_seconds: 60, seconds_left: s, answer_deadline: new Date(a.opened + 30 * 60_000).toISOString(),
    title: s ? "Drought recovery of soil microbes" : "", text: s ? "We measured how quickly soil microbes recover after a drought in three grassland sites. Recovery took weeks rather than days, and the slowest communities were the ones that had been most diverse before. This suggests that diversity alone does not guarantee resilience in dry years." : "" };
};

export function coldreadMock(method: string, path: string, body: unknown): Res {
  if (!path.startsWith("/coldread/") || path === "/coldread/maintenance") return { hit: false };
  const b = (body ?? {}) as Body;
  if (path === "/coldread/me") return ok(me);
  if (path === "/coldread/volunteer") {
    me.volunteer = Boolean(b.active);
    if (!me.volunteer) invites = invites.filter((x) => x.status !== "invited");
    return ok({ volunteer: me.volunteer });
  }
  if (path === "/coldread/invitations") {
    return ok(invites.filter((x) => x.status === "invited" || x.status === "opened").map((x): Invitation => (x.status === "invited"
      ? { assignment_id: x.id, status: "invited", expires_at: at(60) } : { assignment_id: x.id, status: "opened", seconds_left: left(x), answer_deadline: read(x).answer_deadline })));
  }
  const r = /^\/coldread\/reads\/([^/]+)(?:\/(\w+))?$/.exec(path);
  if (r) {
    const a = invites.find((x) => x.id === r[1]);
    if (!a) return err(404, "read not found");
    if (!r[2]) return a.status === "opened" ? ok(read(a)) : err(404, "read not found");
    if (r[2] === "open") {
      if (a.status !== "invited") return err(409, "this read was already opened or is over");
      Object.assign(a, { status: "opened", opened: Date.now() });
      me.reads_left_today -= 1;
      return ok(read(a));
    }
    if (r[2] === "answer") {
      if (left(a) > 0) return err(403, "the 60 seconds are not over yet");
      a.status = "answered";
      me.reads_given += 1;
      me.readers_next = Math.min(5, 2 + me.reads_given);
      return ok({ ok: true });
    }
    a.status = "declined";
    return ok(r[2] === "report" ? { reported: true } : { ok: true });
  }
  if (path === "/coldread/submissions") {
    if (method === "GET") return ok({ items: subs.map((s) => ({ id: s.id, title: s.title, status: s.status, readers_wanted: s.readers_wanted, readings: s.readings.length, created_at: s.created_at })), more: false });
    const s: Submission = { id: `crs_new${++n}`, title: String(b.title ?? ""), abstract: String(b.abstract), target: (b.target as Submission["target"]) ?? "anyone", target_field: (b.target_field as string) || null,
      status: "open", seal_id: null, readers_wanted: me.readers_next, pending_readers: 2, created_at: at(0), open_until: at(14 * 24), readings: [], terms_missed_by_all: [], comparison: null, comparison_by: null, invited: 2, opened_by: 0, max_opens: me.readers_next + 2 };
    subs = [s, ...subs];
    return ok(s);
  }
  const m = /^\/coldread\/submissions\/([^/]+)(?:\/([a-z-]+))?$/.exec(path);
  if (m) {
    const s = subs.find((x) => x.id === m[1]);
    if (!s) return err(404, "submission not found");
    if (method === "DELETE") { subs = subs.filter((x) => x !== s); return ok({ ok: true }); }
    if (m[2] === "close") Object.assign(s, { status: "closed", pending_readers: 0 });
    if (m[2] === "compare") Object.assign(s, { comparison: "Both readers understood that fungi move nitrogen to seedlings. Neither mentioned the shade, which is your main result.", comparison_by: me.ai_ready ? "llm" : "heuristic" });
    if (m[2] === "ai-reader") {
      if (!me.ai_opted_in) return err(403, "turn on AI for your own words in Settings first");
      s.readings = [...s.readings, reading(`crr_ai${++n}`, "AI reader (not a person)", { about: "Nitrogen transfer through fungal networks.", found: "Shaded seedlings received twice as much nitrogen.", matters: "It shows that networks favour plants that need it.", confused: "How the networks were cut." }, { ai: true })];
    }
    return ok(s);
  }
  const g = /^\/coldread\/readings\/([^/]+)\/(helpful|report)$/.exec(path);
  if (g) {
    for (const s of subs) {
      const x = s.readings.find((z) => z.id === g[1]);
      if (!x) continue;
      if (g[2] === "report") { s.readings = s.readings.filter((z) => z !== x); return ok({ reported: true }); }
      if (x.helpful !== null) return err(409, "already marked");
      x.helpful = Boolean(b.helpful);
      return ok({ helpful: x.helpful, assist_created: x.can_thank_by_name && x.helpful });
    }
    return err(404, "reading not found");
  }
  return { hit: false };
}
