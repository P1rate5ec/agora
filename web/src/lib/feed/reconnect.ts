/** The feed asked the member to connect it again (services feed/reconnect.py): the engine refused their token, so
 * reads answer `{items: [], feed_linked: false}` and writes 409 `{code: "feed_reconnect"}`. Not an error to show as
 * one: screens show the "Connect your feed" step with a calm explanation instead. */
import { useSyncExternalStore } from "react";
import { ApiError, onApiError } from "@/lib/api/http";

export function isFeedReconnect(e: unknown): boolean {
  if (!(e instanceof ApiError) || e.status !== 409) return false;
  const code = (b: unknown) => (b && typeof b === "object" ? (b as { code?: unknown }).code : undefined);
  return code(e.body) === "feed_reconnect" || code(e.detail) === "feed_reconnect";
}

// A tiny store. `paused`: some feed call was refused this way (cards show the reconnect step). `asked`: a write was
// refused, so the shell offers the step in a sheet until the member closes it.
let asked = false;
let paused = false;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
let wired = false;
function wire(): void {
  if (wired) return;
  wired = true;
  onApiError((e, method) => {
    if (!isFeedReconnect(e)) return;
    if (!paused) { paused = true; emit(); }
    if (method !== "GET") setFeedReconnectAsked(true);
  });
}
export function setFeedReconnectAsked(on: boolean): void {
  if (asked === on) return;
  asked = on;
  emit();
}
const subscribe = (l: () => void) => { wire(); listeners.add(l); return () => { listeners.delete(l); }; };

/** True after a feed write was refused because the feed needs reconnecting (anywhere in the app). */
export function useFeedReconnectAsked(): boolean {
  return useSyncExternalStore(subscribe, () => asked, () => false);
}

/** True once any feed call was refused because the feed needs reconnecting (reads included). */
export function useFeedPaused(): boolean {
  return useSyncExternalStore(subscribe, () => paused, () => false);
}
/** Tests: forget both flags. */
export function resetFeedReconnect(): void { asked = false; paused = false; emit(); }
