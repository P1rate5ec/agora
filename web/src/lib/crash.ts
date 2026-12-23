/**
 * Tells the API that an error page was shown: the route's pattern and Next.js' error digest, nothing else. No message, no
 * stack, no address, no ids, no sign-in (publicRequest). Server side: services/agora/modules/support/crashes.py.
 */
import { publicRequest } from "@/lib/api/public";

type Params = Record<string, string | string[] | undefined>;
const WORD = /^[a-z][a-z-]{0,30}$/;
const MAX_PER_LOAD = 5;
const sent = new Set<string>();

/** `/chats/42` with params {groupId: "42"} -> `/chats/[groupId]`. Whatever is neither a parameter nor a plain lower-case
 * word becomes `[...]`. Without params (the root error page, where the router is gone) only the first word is kept: a
 * later one could be a name. */
export function routePattern(pathname: string, params: Params | null): string {
  const names = new Map<string, string>();
  for (const [k, v] of Object.entries(params ?? {})) for (const x of Array.isArray(v) ? v : [v]) if (x) names.set(x, k);
  const decoded = (s: string) => { try { return decodeURIComponent(s); } catch { return s; } };
  const parts = pathname.split("/").filter(Boolean).slice(0, 8).map((s, i) => {
    const param = names.get(s) ?? names.get(decoded(s));
    if (param && /^[A-Za-z]{1,30}$/.test(param)) return `[${param}]`;
    return WORD.test(s) && (params !== null || i === 0) ? s : "[...]";
  });
  return `/${parts.join("/")}`;
}

/** Next.js' hash of a server error; "" for an error thrown in the browser. */
export function digestOf(error: unknown): string {
  const d = (error as { digest?: unknown } | null | undefined)?.digest;
  return typeof d === "string" && /^[A-Za-z0-9_-]{1,40}$/.test(d) ? d : "";
}

/** Once per route and digest per page load, and a handful in all: a retry that fails again is the same crash. */
export function reportCrash(error: unknown, pathname: string, params: Params | null): void {
  const route = routePattern(pathname, params);
  const digest = digestOf(error);
  const key = `${route} ${digest}`;
  if (sent.has(key) || sent.size >= MAX_PER_LOAD) return;
  sent.add(key);
  void publicRequest("POST", "/support/crash", { route, digest }).catch(() => { /* counting is not worth another error */ });
}

/** A page built before the last release asks for files that are gone: only a full reload helps. */
export function isStaleBuild(error: unknown): boolean {
  return error instanceof Error && (error.name === "ChunkLoadError"
    || /loading (css )?chunk|dynamically imported module|importing a module script failed/i.test(error.message));
}

export function resetCrashReportsForTests(): void {
  sent.clear();
}
