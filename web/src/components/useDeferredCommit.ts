"use client";
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";

/** How long an undo toast offers its button (the kit's default for a toast with an action). */
export const UNDO_MS = 6000;
/** The API call waits this much longer than the toast, so a tap on Undo near the end still lands first. */
const GRACE_MS = 800;

/** Holds an API call back while an undo toast is showing, for actions the server cannot undo (skip, save, decline,
 * withdraw). `schedule(id, run)` starts the wait; `cancel(id)` is the Undo button (true if nothing was sent yet).
 * Anything still waiting when the screen unmounts is sent at once, so leaving the page never loses an action. */
export function useDeferredCommit(delayMs = UNDO_MS + GRACE_MS) {
  const pending = useRef(new Map<string, { timer: ReturnType<typeof setTimeout>; run: () => void }>());

  const schedule = useCallback((id: string, run: () => void) => {
    const prev = pending.current.get(id);
    if (prev) clearTimeout(prev.timer);
    const timer = setTimeout(() => { pending.current.delete(id); run(); }, delayMs);
    pending.current.set(id, { timer, run });
  }, [delayMs]);

  const cancel = useCallback((id: string): boolean => {
    const p = pending.current.get(id);
    if (!p) return false;
    clearTimeout(p.timer);
    pending.current.delete(id);
    return true;
  }, []);

  useEffect(() => {
    const map = pending.current;
    return () => {
      for (const p of map.values()) { clearTimeout(p.timer); p.run(); }
      map.clear();
    };
  }, []);

  return { schedule, cancel };
}

const PHONE_Q = "(max-width: 680px)";
const phoneNow = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(PHONE_Q).matches;
function phoneSub(cb: () => void): () => void {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return () => {};
  const mq = window.matchMedia(PHONE_Q);
  mq.addEventListener?.("change", cb);
  return () => mq.removeEventListener?.("change", cb);
}

/** True on phone-sized screens (<= 680px, the width where sheets slide up from the bottom). False on the server. */
export function usePhoneWidth(): boolean {
  return useSyncExternalStore(phoneSub, phoneNow, () => false);
}
