"use client";
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";

const PHONE = "(max-width: 860px)";

function subscribe(cb: () => void): () => void {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return () => {};
  const mq = window.matchMedia(PHONE);
  mq.addEventListener?.("change", cb);
  return () => mq.removeEventListener?.("change", cb);
}
const snapshot = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(PHONE).matches;

/** True on phone-width screens (the shell's bottom-nav breakpoint): the composer lives in a sheet behind the Fab there,
 * and inline at the top of the feed on wider screens. False during server rendering and where matchMedia is missing. */
export function useIsPhone(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}

/** `reload()` from useApi returns nothing; PullToRefresh wants a promise that settles when the new data is in.
 * Resolves when the request in flight finishes (or after 15 s, so the spinner never sticks). */
export function useReloadPromise(state: { reload: () => void; fetching: boolean }): () => Promise<void> {
  const waiters = useRef<(() => void)[]>([]);
  const { reload, fetching } = state;
  useEffect(() => {
    if (fetching) return;
    const w = waiters.current;
    waiters.current = [];
    w.forEach((f) => f());
  }, [fetching]);
  return useCallback(() => new Promise<void>((resolve) => {
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    waiters.current.push(finish);
    setTimeout(finish, 15_000);
    reload();
  }), [reload]);
}
