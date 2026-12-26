/**
 * Design-QA switch for MOCK MODE ONLY: `?mockState=error|denied|gone|limit|offline|slow|empty|stress` (and `?mockState=off` to clear) makes every
 * screen's content requests fail, answer slowly, come back empty or come back hard to lay out, so each screen's
 * ErrorState, Skeleton, EmptyState and overflow can be looked at. The choice is kept in sessionStorage for this tab.
 *   error  GET requests for screen content fail with a 503; denied, gone, limit and offline: the same with a 403, a 404,
 *          a 429 and no connection;
 *   slow   GET requests answer after 3 s (writes too, so optimistic UI shows);
 *   empty  GET lists come back empty (top-level arrays and array fields of the answer);
 *   stress GET answers get very long, right-to-left and non-Latin names and texts, and lists of 1,000 rows.
 * The shell's own requests (who am I, features, unread counts, avatars, rank badges) are left alone so the chrome
 * still renders. Outside mock mode this returns "off" whatever the URL says, and the real HTTP layer never calls it
 * (the mock router that does is only loaded in mock mode).
 */
import { isMock } from "../http";

export type QaState = "off" | "error" | "denied" | "gone" | "limit" | "offline" | "slow" | "empty" | "stress";
const KEY = "agora.mockState";
const STATES: QaState[] = ["error", "denied", "gone", "limit", "offline", "slow", "empty", "stress"];
export const QA_SLOW_MS = 3000;
/** The shell keeps working in every QA state. */
const SHELL = [/^\/account\/me$/, /^\/features$/, /^\/notifications\/unread-count$/, /^\/chat\/unread$/, /^\/avatars\/batch$/,
  /^\/reputation\/flair$/, /^\/profile\/onboarding$/, /^\/feedlink/];

export function qaState(): QaState {
  if (!isMock() || typeof window === "undefined") return "off";
  let stored: string | null = null;
  try {
    const asked = new URLSearchParams(window.location.search).get("mockState");
    if (asked === "off") window.sessionStorage.removeItem(KEY);
    else if (asked && (STATES as string[]).includes(asked)) window.sessionStorage.setItem(KEY, asked);
    stored = window.sessionStorage.getItem(KEY);
  } catch { /* storage blocked: no QA state */ }
  return (STATES as string[]).includes(stored ?? "") ? (stored as QaState) : "off";
}

/** Whether this request is one the QA state applies to (screen content, not the shell). */
export function qaApplies(method: string, path: string): boolean {
  return !SHELL.some((re) => re.test(path)) && (method === "GET" || qaState() === "slow");
}

/** An "empty" answer of the same shape: top-level arrays, and array fields of a top-level object, emptied. */
export function emptied<T>(out: T): T {
  if (Array.isArray(out)) return [] as T;
  if (out && typeof out === "object") {
    const o = { ...(out as Record<string, unknown>) };
    for (const [k, v] of Object.entries(o)) if (Array.isArray(v)) o[k] = [];
    return o as T;
  }
  return out;
}

/** What each error state answers: the forms an API failure takes, not only "down". Offline is status 0, as in ../http. */
export const QA_ERRORS: Partial<Record<QaState, { status: number; message: string }>> = {
  error: { status: 503, message: "Agora is not reachable right now. Try again in a moment." },
  denied: { status: 403, message: "You do not have access to this." },
  gone: { status: 404, message: "not found" },
  limit: { status: 429, message: "Too many requests. Wait a minute and try again." },
  offline: { status: 0, message: "Could not reach Agora. Check your connection and try again." },
};

const LONG = "Wolfeschlegelsteinhausenbergerdorff-Featherstonehaugh";
const NAMES = [`Dr. Maria-Alexandra ${LONG} of the Institute for Very Long Names`, LONG, "عبد الرحمن بن محمد الخوارزمي",
  "नारायणस्वामी वेंकटेश्वरन अय्यर", "Οδυσσέας Παπαδημητρακόπουλος", "陈思远", "Nguyễn Thị Ánh Tuyết", "X"];
const TEXTS = [
  `One very long word: ${"antidisestablishmentarianism".repeat(6)}. ${"Then a normal sentence that keeps going, so the clamp and the wrap both have work to do. ".repeat(6)}`,
  "هذا نص طويل يُقرأ من اليمين إلى اليسار، مع اسم Agora بالحروف اللاتينية ورقم 2026 في وسطه.",
  "यह देवनागरी में लिखा एक लंबा वाक्य है जो दो पंक्तियों से आगे जाता है ताकि पंक्ति की ऊँचाई दिखे।",
  "https://example.org/a/very/long/link/without/any/break/that/would/push/the/page/sideways/if/it/could?with=a&query=string",
  "这是一段没有空格的较长文字，用来检查换行和行高是否正常，并确认界面不会因此横向滚动。",
];
const NAME_KEYS = new Set(["display_name", "name", "title", "sender_name", "other_display_name", "from_display_name", "to_display_name"]);
const TEXT_KEYS = new Set(["bio", "headline", "why", "excerpt", "preview", "description", "note", "snippet", "bridge", "body", "text", "content"]);
const ID_KEYS = ["id", "user_id", "conversation_id"];
/** How long the stress state makes a list. */
export const QA_MANY = 1000;

/** The same answer with awkward content: long, right-to-left and non-Latin names and texts, and lists of 1,000. */
export function stressed<T>(out: T): T {
  let n = 0;
  const words = (v: unknown, key = ""): unknown => {
    if (typeof v === "string" && v) return NAME_KEYS.has(key) ? NAMES[n++ % NAMES.length] : TEXT_KEYS.has(key) ? TEXTS[n++ % TEXTS.length] : v;
    if (Array.isArray(v)) return v.map((x) => words(x));
    if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, words(x, k)]));
    return v;
  };
  const many = (list: unknown[]): unknown[] => {
    const rows = list.filter((x): x is Record<string, unknown> => !!x && typeof x === "object" && ID_KEYS.some((k) => k in x));
    if (!rows.length) return list.map((x) => words(x));
    return Array.from({ length: QA_MANY }, (_, i) => {
      const row = words(rows[i % rows.length]) as Record<string, unknown>;
      if (i >= rows.length) for (const k of ID_KEYS) if (typeof row[k] === "string") row[k] = `${String(row[k])}-${i}`;
      return row;
    });
  };
  if (Array.isArray(out)) return many(out) as T;
  if (out && typeof out === "object") {
    return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, Array.isArray(v) ? many(v) : words(v, k)])) as T;
  }
  return out;
}
