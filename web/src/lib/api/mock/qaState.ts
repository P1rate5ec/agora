/**
 * Design-QA switch for MOCK MODE ONLY: `?mockState=error|slow|empty` (and `?mockState=off` to clear) makes every
 * screen's content requests fail, answer slowly or come back empty, so each screen's ErrorState, Skeleton and
 * EmptyState can be looked at. The choice is kept in sessionStorage for this tab (it survives in-app navigation).
 *   error  GET requests for screen content fail with a 503;
 *   slow   GET requests answer after 3 s (writes too, so optimistic UI shows);
 *   empty  GET lists come back empty (top-level arrays and array fields of the answer).
 * The shell's own requests (who am I, features, unread counts, avatars, rank badges) are left alone so the chrome
 * still renders. Outside mock mode this returns "off" whatever the URL says, and the real HTTP layer never calls it
 * (the mock router that does is only loaded in mock mode).
 */
import { isMock } from "../http";

export type QaState = "off" | "error" | "slow" | "empty";
const KEY = "agora.mockState";
const STATES: QaState[] = ["error", "slow", "empty"];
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
