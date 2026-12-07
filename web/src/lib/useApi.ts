"use client";
import { useCallback, useEffect, useRef, useState } from "react";

export interface ApiState<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  reload: () => void;
  setData: (d: T) => void;
}

/** Load data from an API call on mount (and when deps change).
 *
 * Audit M12: when the deps change (another group, person or route) the previous data is cleared and `loading` is
 * true again, so the old record never shows under the new route, and results of requests that were superseded are
 * ignored. `reload()` refetches the same record quietly: data, error and `loading` stay as they are until the answer
 * comes (screens render through `<Async>`, which would unmount their children, and any status message, on loading). */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [data, setDataState] = useState<T | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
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
    }
    let alive = true;
    const current = () => alive && id === requestId.current;
    fn()
      .then((d) => {
        if (current()) { setDataState(d); setError(null); }
      })
      .catch((e: unknown) => {
        if (current()) setError(e instanceof Error ? e.message : "Something went wrong");
      })
      .finally(() => {
        if (current()) setLoading(false);
      });
    return () => {
      // A newer effect run (or unmount) supersedes this request.
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick, ...deps]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  // A local update wins over a fetch still in flight.
  const setData = useCallback((d: T) => {
    requestId.current++;
    setDataState(d);
    setError(null);
    setLoading(false);
  }, []);
  return { data, error, loading, reload, setData };
}
