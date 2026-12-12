"use client";
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { withKeepalive } from "@/lib/api/http";

/** How long an undo toast offers its button (the kit's default for a toast with an action). */
export const UNDO_MS = 6000;

/** Holds an API call back while an undo toast is showing, for actions the server cannot undo (skip, save, decline,
 * withdraw). `schedule(id, run)` parks the call and returns `commit`: pass it as the toast's `onClose`, so the call is
 * sent exactly when the undo window ends (timed out, closed or pushed out), never twice. `cancel(id)` is the Undo
 * button (true if nothing was sent yet). Anything still waiting is sent at once when the screen unmounts, and with
 * fetch keepalive when the page is hidden or closed (pagehide / visibility hidden), so leaving never loses an action. */
export function useDeferredCommit() {
  const pending = useRef(new Map<string, { token: number; run: () => void }>());
  const seq = useRef(0);

  const flush = useCallback((id: string, token?: number) => {
    const p = pending.current.get(id);
    if (!p || (token !== undefined && p.token !== token)) return;
    pending.current.delete(id);
    p.run();
  }, []);

  const schedule = useCallback((id: string, run: () => void): (() => void) => {
    const token = ++seq.current;
    pending.current.set(id, { token, run });
    return () => flush(id, token);
  }, [flush]);

  const cancel = useCallback((id: string): boolean => pending.current.delete(id), []);

  useEffect(() => {
    const map = pending.current;
    const flushAll = () => {
      const runs = [...map.values()];
      map.clear();
      for (const p of runs) p.run();
    };
    const hidden = () => { if (map.size) withKeepalive(flushAll); };
    const onVisibility = () => { if (document.visibilityState === "hidden") hidden(); };
    window.addEventListener("pagehide", hidden);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("pagehide", hidden);
      document.removeEventListener("visibilitychange", onVisibility);
      flushAll();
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
