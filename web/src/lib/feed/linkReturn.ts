/**
 * Connecting the feed leaves Agora for a moment and comes back to `/` with `?feed=linked` or `?feed=error&reason=...`.
 * This remembers where the member pressed the button, so they come back to that screen (Home, onboarding), and not
 * always to Settings.
 */
import { useEffect, useState } from "react";

const KEY = "agora.feed.from";
const PLACES = ["/home", "/onboarding"];

export interface FeedLinkResult { feed: string; reason?: string }

export function rememberLinkStart(): void {
  try {
    const p = window.location.pathname;
    if (PLACES.includes(p)) window.sessionStorage.setItem(KEY, p);
    else window.sessionStorage.removeItem(KEY);
  } catch { /* storage blocked: back to Settings */ }
}

/** The screen to go back to. */
export function linkStart(): string {
  try {
    const p = window.sessionStorage.getItem(KEY) ?? "";
    return PLACES.includes(p) ? p : "/settings";
  } catch {
    return "/settings";
  }
}

/** The outcome in this page's address, read once and removed from it (a reload does not say it again). */
export function useFeedLinkResult(): FeedLinkResult | null {
  const [result, setResult] = useState<FeedLinkResult | null>(null);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const feed = q.get("feed");
    if (feed !== "linked" && feed !== "error") return;
    const reason = q.get("reason") ?? undefined;
    window.history.replaceState(window.history.state, "", window.location.pathname);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the address is only readable after mount
    setResult({ feed, ...(reason ? { reason } : {}) });
  }, []);
  return result;
}
