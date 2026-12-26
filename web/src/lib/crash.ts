/**
 * Tells the API that something broke: the route's pattern and a code (Next.js' error digest, or a hash of where in the
 * code it happened), plus which build this is. No message, no stack text, no address, no ids, no sign-in
 * (publicRequest). A member can turn it off (Settings, Privacy); a browser asking not to be tracked sends nothing.
 * Server side: services/agora/modules/support/crashes.py.
 */
import { publicRequest } from "@/lib/api/public";
import { config } from "@/lib/config";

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

const OPT_OUT = "agora.errorReports";

/** False when the member switched reports off here, or the browser asks not to be tracked. */
export function reportsAllowed(): boolean {
  if (typeof navigator !== "undefined" && (navigator.doNotTrack === "1" || (navigator as { globalPrivacyControl?: boolean }).globalPrivacyControl)) return false;
  try { return window.localStorage.getItem(OPT_OUT) !== "off"; } catch { return true; }
}

export function setReportsAllowed(on: boolean): void {
  try {
    if (on) window.localStorage.removeItem(OPT_OUT);
    else window.localStorage.setItem(OPT_OUT, "off");
  } catch { /* storage blocked: nothing to remember it in */ }
}

/** A short code for where an error was thrown: its kind and the first two places in the app's own files. The message is
 * never read (it may quote what somebody typed). "" when the browser gives no usable stack. */
export function codeOf(error: unknown, origin = typeof window === "undefined" ? "" : window.location.origin): string {
  if (!(error instanceof Error) || typeof error.stack !== "string") return "";
  const places = error.stack.split("\n").filter((l) => origin && l.includes(origin))
    .map((l) => /\/([A-Za-z0-9._~%-]{1,80}\.js)(?:\?[^:]*)?:(\d+):(\d+)/.exec(l)).filter(Boolean)
    .slice(0, 2).map((m) => `${m![1]}:${m![2]}:${m![3]}`);
  if (!places.length) return "";
  let h = 0x811c9dc5;
  for (const c of `${error.name} ${places.join(" ")}`) h = Math.imul(h ^ c.charCodeAt(0), 0x01000193) >>> 0;
  return `b-${h.toString(16)}`;
}

/** Errors no error page catches (a failed handler, a promise nobody waited for). Returns how to stop listening. */
export function listenForErrors(): () => void {
  const report = (error: unknown) => {
    if (codeOf(error)) reportCrash(error, window.location.pathname, null);  // nothing from extensions or other sites
  };
  const onError = (e: ErrorEvent) => report(e.error);
  const onRejection = (e: PromiseRejectionEvent) => report(e.reason);
  window.addEventListener("error", onError);
  window.addEventListener("unhandledrejection", onRejection);
  return () => {
    window.removeEventListener("error", onError);
    window.removeEventListener("unhandledrejection", onRejection);
  };
}

/** Once per route and digest per page load, and a handful in all: a retry that fails again is the same crash. */
export function reportCrash(error: unknown, pathname: string, params: Params | null): void {
  if (!reportsAllowed()) return;
  const route = routePattern(pathname, params);
  const digest = digestOf(error) || codeOf(error);
  const key = `${route} ${digest}`;
  if (sent.has(key) || sent.size >= MAX_PER_LOAD) return;
  sent.add(key);
  void publicRequest("POST", "/support/crash", { route, digest, ...(config.release && { release: config.release }) }).catch(() => { /* counting is not worth another error */ });
}

/** A page built before the last release asks for files that are gone: only a full reload helps. */
export function isStaleBuild(error: unknown): boolean {
  return error instanceof Error && (error.name === "ChunkLoadError"
    || /loading (css )?chunk|dynamically imported module|importing a module script failed/i.test(error.message));
}

export function resetCrashReportsForTests(): void {
  sent.clear();
}
