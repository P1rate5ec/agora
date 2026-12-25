"use client";
import { useEffect, useRef } from "react";

/** Calls `lock` after `minutes` without a key press, tap or scroll. By the clock, not by counting ticks, so a laptop that
 * slept or a tab the browser paused locks as soon as it wakes, before anything is shown for long. */
export function useIdleLock(minutes: number, lock: () => void): void {
  const fn = useRef(lock);
  useEffect(() => { fn.current = lock; });
  useEffect(() => {
    let last = Date.now();
    let done = false;
    const over = () => {
      if (done || Date.now() - last < minutes * 60_000) return done;
      done = true;
      fn.current();
      return true;
    };
    const active = () => { if (!over()) last = Date.now(); };
    const events = ["pointerdown", "keydown", "wheel", "touchmove"] as const;
    for (const e of events) window.addEventListener(e, active, { passive: true, capture: true });
    document.addEventListener("visibilitychange", over);
    window.addEventListener("focus", over);
    const t = setInterval(over, 5_000);
    return () => {
      for (const e of events) window.removeEventListener(e, active, { capture: true });
      document.removeEventListener("visibilitychange", over);
      window.removeEventListener("focus", over);
      clearInterval(t);
    };
  }, [minutes]);
}
