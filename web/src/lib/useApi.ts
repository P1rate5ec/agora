"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { withSignal } from "@/lib/api/http";

export interface ApiState<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  /** True while any request is in flight, including a quiet `reload()` (where `loading` stays false). */
  fetching: boolean;
  reload: () => void;
  setData: (d: T) => void;
}

/** Load data from an API call on mount (and when deps change).
 *
 * Audit M12: when the deps change (another group, person or route) the previous data is cleared and `loading` is
 * true again, so the old record never shows under the new route, and results of requests that were superseded are
 * ignored. `reload()` refetches the same record quietly: data, error and `loading` stay as they are until the answer
 * comes (screens render through `<Async>`, which would unmount their children, and any status message, on loading).
 *
 * Audit Kimi M8: every run gets its own AbortController. A dependency change, a `reload()`, `setData()` or unmount
 * aborts the request in flight, so superseded network work is cancelled, not just ignored. `fn` receives the signal;
 * requests it starts synchronously also pick it up through `withSignal` without passing it. `fetching` reports any
 * request in flight. */
export function useApi<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [data, setDataState] = useState<T | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(true);
  const controller = useRef<AbortController | null>(null);
  const [tick, setTick] = useState(0);
  const requestId = useRef(0);
  const lastDeps = useRef<unknown[] | null>(null);

  useEffect(() => {
    const id = ++requestId.current;
    const prev = lastDeps.current;
    const depsChanged = prev === null || prev.length !== deps.length || prev.some((d, i) => !Object.is(d, deps[i]));
    lastDeps.current = deps;
    if (depsChanged) {
      setDataState(undefined);
      setError(null);
      setLoading(true);
      setFetching(true);
    }
    let alive = true;
    const ctrl = new AbortController();
    controller.current = ctrl;
    const current = () => alive && !ctrl.signal.aborted && id === requestId.current;
    let p: Promise<T>;
    try {
      p = withSignal(ctrl.signal, () => fn(ctrl.signal));
    } catch (e) {
      p = Promise.reject(e);
    }
    p
      .then((d) => {
        if (current()) { setDataState(d); setError(null); }
      })
      .catch((e: unknown) => {
        if (current()) setError(e instanceof Error ? e.message : "Something went wrong");
      })
      .finally(() => {
        if (current()) { setLoading(false); setFetching(false); }
      });
    return () => {
      // A newer effect run (or unmount) supersedes this request: cancel it.
      alive = false;
      ctrl.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick, ...deps]);

  const reload = useCallback(() => {
    setFetching(true);
    setTick((t) => t + 1);
  }, []);
  // A local update wins over a fetch still in flight.
  const setData = useCallback((d: T) => {
    requestId.current++;
    controller.current?.abort();
    setDataState(d);
    setError(null);
    setLoading(false);
    setFetching(false);
  }, []);
  return { data, error, loading, fetching, reload, setData };
}
