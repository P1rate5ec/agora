/**
 * What a member typed and did not send yet, kept for a reload, a sign-in that ran out and a wrong tap on Back.
 *
 * In this tab's session storage only: it does not outlive the tab, never leaves the device, and signing out removes it.
 * Every draft belongs to the member who wrote it, so the next person to sign in in the same tab never sees it.
 */
import { getSessionState } from "./auth/session";

const PREFIX = "agora.draft.";

function keyOf(name: string): string {
  return `${PREFIX}${getSessionState().session?.userId ?? "-"}.${name}`;
}

export function loadDraft<T>(name: string): T | null {
  try {
    const raw = typeof window === "undefined" ? null : window.sessionStorage.getItem(keyOf(name));
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

/** `null` removes it. */
export function saveDraft(name: string, draft: unknown): void {
  try {
    if (draft === null || draft === undefined) window.sessionStorage.removeItem(keyOf(name));
    else window.sessionStorage.setItem(keyOf(name), JSON.stringify(draft));
  } catch {
    /* storage full or blocked: drafts are a convenience */
  }
}

/** Signing out: nobody's unsent words stay in the tab. */
export function forgetDrafts(): void {
  try {
    for (const k of Object.keys(window.sessionStorage)) if (k.startsWith(PREFIX)) window.sessionStorage.removeItem(k);
  } catch {
    /* storage blocked: there are none */
  }
}
