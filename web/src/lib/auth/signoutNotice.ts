/** What "Sign out everywhere" really did, carried from Settings to the sign-in page it sends the member to: the
 * page that would have shown it is gone by then. Kept in this tab only, read once, ignored after a few minutes. The
 * words come from the API (services/agora/modules/security/signout.py), so nobody is told more ended than did. */
import type { SignOutEverywhere } from "@/lib/api/security";

const KEY = "agora.signoutNotice";
export const SIGNOUT_NOTICE_TTL_MS = 10 * 60_000;

export interface SignoutNotice {
  message: string;
  /** The parts that may still be open, in plain words. Empty when everything ended. */
  stillOpen: string[];
}

export function saveSignoutNotice(r: SignOutEverywhere): void {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify({ m: r.message, o: r.still_open, t: Date.now() }));
  } catch {
    // storage refused: the member still lands on the sign-in page, just without the summary
  }
}

export function takeSignoutNotice(now = Date.now()): SignoutNotice | null {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    if (!raw) return null;
    window.sessionStorage.removeItem(KEY);
    const v = JSON.parse(raw) as { m?: unknown; o?: unknown; t?: unknown };
    if (typeof v.m !== "string" || !v.m || typeof v.t !== "number" || now - v.t > SIGNOUT_NOTICE_TTL_MS) return null;
    return { message: v.m, stillOpen: Array.isArray(v.o) ? v.o.filter((x): x is string => typeof x === "string") : [] };
  } catch {
    return null;
  }
}
