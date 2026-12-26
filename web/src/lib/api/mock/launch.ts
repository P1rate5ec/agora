/** Mock of the staff "Launch" page: services/agora/modules/staffaudit/launch_routes.py. */
import type { TodayView, HealthItem, LaunchFigures, LaunchStep, People, StepKey } from "../launch";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const p = (n: number): People => { const low = Math.floor(n / 5) * 5; return { low, text: low < 5 ? "fewer than 5" : `${low} to ${low + 4}` }; };
const day = (back: number) => new Date(Date.now() - back * 86_400_000).toISOString().slice(0, 10);
const LABELS: Record<StepKey, string> = { confirmed: "Confirmed on the waitlist", invited: "Invited", joined: "Joined", onboarded: "Finished onboarding",
  suggestion: "Used a suggestion", sent: "Sent a connect request", accepted: "Had a request accepted", posted: "Posted or answered",
  week1: "Came back in week 1", week2: "Came back in week 2" };
const N: Record<StepKey, number> = { confirmed: 86, invited: 60, joined: 41, onboarded: 33, suggestion: 26, sent: 18, accepted: 11, posted: 9, week1: 17, week2: 3 };
const DAILY: StepKey[] = ["confirmed", "invited", "joined", "onboarded", "suggestion", "sent", "accepted", "posted"];

function figures(): LaunchFigures {
  const steps = (Object.keys(LABELS) as StepKey[]).map((key): LaunchStep => ({ key, label: LABELS[key], people: p(N[key]), of: key === "week1" ? p(31) : key === "week2" ? p(22) : null }));
  const monday = (back: number) => { const d = new Date(Date.now() - 86_400_000); return day(1 + ((d.getUTCDay() + 6) % 7) + 7 * back); };
  const cohort = (back: number, share: number) => ({ start: monday(back), steps: Object.fromEntries((Object.keys(LABELS) as StepKey[]).filter((k) => k !== "confirmed")
    .map((k) => [k, (k === "week1" && back < 2) || (k === "week2" && back < 3) ? null : p(N[k] * share)])) });
  return { last_day: day(1), counted_at: new Date().toISOString(), return_days: 90, steps, median_hours: 52,
    days: Array.from({ length: 28 }, (_, i) => ({ start: day(i + 1), steps: Object.fromEntries(DAILY.map((k, j) => [k, p(i % 7 === 2 ? N[k] / 4 : (i + j) % 6)])) })),
    cohorts: [cohort(0, 0.2), cohort(1, 0.3), cohort(3, 0.5)] };
}

const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
const HEALTH: HealthItem[] = [
  { key: "setup_failed", count: 2, oldest_at: ago(50) }, { key: "mail_waiting", count: 0, oldest_at: null }, { key: "mail_failed", count: 0, oldest_at: null },
  { key: "invites_undelivered", count: 1, oldest_at: ago(30) }, { key: "replies_failed", count: 0, oldest_at: null }, { key: "deliveries_dead", count: 3, oldest_at: ago(70) },
  { key: "page_errors", count: 4, oldest_at: null }, { key: "reports", count: 1, oldest_at: ago(9) }, { key: "appeals", count: 0, oldest_at: null },
  { key: "tickets", count: 1, oldest_at: ago(20) }, { key: "privacy", count: 1, oldest_at: ago(5) }, { key: "feedback", count: 0, oldest_at: null },
];
const TODAY = (): TodayView => ({ checked_at: new Date().toISOString(), urgent: 0, staff: 1, report_hours: 24,
  queues: [
    { key: "reports", label: "Reports", count: 1, oldest_at: ago(30), late: true, href: "/moderation" },
    { key: "appeals", label: "Appeals", count: 1, oldest_at: ago(20), late: false, href: "/moderation?tab=appeals" },
    { key: "tickets", label: "Support messages", count: 0, oldest_at: null, late: false, href: "/support-queue" },
  ],
  features: [], second_person: [{ kind: "suspend", report_id: "r_two", appeal_id: null, user_id: "u_x", since: ago(5), mine: true, expires_at: null }],
  safeguards: { freeze: false, evidence: false, pictures: false } });

function serviceHealth() {
  const few = { low: 0, text: "fewer than 5" };
  return {
    checked_at: new Date().toISOString(), overall: "ok", slow_ms: 1000,
    status: [{ key: "database", label: "Database", state: "ok", text: "Answering." }, { key: "worker", label: "Background worker", state: "ok", text: "Running." }],
    day: { requests: 1200, errors: 1, error_rate: 0.08, p95_ms: 250 },
    slowest: [{ method: "GET", route: "/v1/feed/home", requests: 90, errors: 0, p50_ms: 250, p95_ms: 1000 }],
    queues: { events_waiting: 0, events_dead: 0, tasks_waiting: 0, tasks_dead: 0, oldest_event_waiting_s: null },
    features: [{ module: "questions", channel: "core", switched_at: new Date().toISOString(), week_over: false,
      numbers: { used: { low: 10, text: "10 to 14" }, acted: { low: 5, text: "5 to 9" }, reports: few, opted_out: few, requests: 340, errors: 2, error_rate: 0.59, p95_ms: 500 } }],
  };
}

export function launchMock(method: string, path: string): Res {
  if (method === "GET" && path === "/staffaudit/today") return ok(TODAY());
  if (method === "GET" && path === "/staffaudit/launch") return ok(figures());
  if (method === "GET" && path === "/staffaudit/health") return ok(serviceHealth());
  if (method === "GET" && path === "/staffaudit/launch/health") return ok({ checked_at: new Date().toISOString(), mail_relay: "smtp", crash_days: 7, items: HEALTH });
  if (method === "POST" && path === "/staffaudit/launch/export") return ok("table,starting,step,people,out_of\r\ntotal,,Joined,40 to 44,\r\n");
  return { hit: false };
}
