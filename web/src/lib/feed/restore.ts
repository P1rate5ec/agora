/**
 * What a list looked like when the member left it, so Back shows the same posts at the same place instead of a skeleton
 * at the top. Kept in memory only, used only for a Back/Forward move, by the same member, within a few minutes, and only
 * if nothing was sent to the server since (a like, a block or a delete must never be undone on screen).
 */
import { mutationCount } from "@/lib/api/http";
import { getSession } from "@/lib/auth/session";

const KEEP_MS = 5 * 60_000;
const POP_MS = 3_000;
const kept = new Map<string, { at: number; user: string; sent: number; value: unknown }>();
let popped = 0;
if (typeof window !== "undefined") window.addEventListener("popstate", () => { popped = Date.now(); });

const user = () => (typeof window === "undefined" ? "" : getSession()?.userId ?? "");

export function keep<T>(name: string, value: T): void {
  kept.set(name, { at: Date.now(), user: user(), sent: mutationCount(), value });
}

/** The kept value, only when this screen is being shown by Back or Forward. */
export function restored<T>(name: string): T | undefined {
  if (!popped || Date.now() - popped > POP_MS) return undefined;
  const e = kept.get(name);
  if (!e || e.user !== user() || e.sent !== mutationCount() || Date.now() - e.at > KEEP_MS) return undefined;
  return e.value as T;
}
