"use client";
import { useCallback, useState } from "react";

export const problem = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Please try again.");

/** Runs one request at a time and keeps what to show: busy, the error, or a short "done" line. */
export function useAct() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const run = useCallback(async (fn: () => Promise<unknown>, done?: string): Promise<boolean> => {
    setBusy(true); setErr(null); setOk(null);
    try {
      await fn();
      setOk(done ?? null);
      return true;
    } catch (e) {
      setErr(problem(e));
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, err, ok, run };
}
