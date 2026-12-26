"use client";
import { useCallback, useState } from "react";

/** "too many questions" -> "Too many questions." : the API's short reasons, shown as sentences. */
export function sentence(text: string): string {
  const t = text.trim();
  if (!t) return t;
  return `${t[0]!.toUpperCase()}${t.slice(1)}${/[.!?…]$/.test(t) ? "" : "."}`;
}
export const errorText = (x: unknown, fallback = "That did not work. Try again."): string => (x instanceof Error && x.message ? sentence(x.message) : fallback);

/** One action at a time with its error in words: `run` answers the result, or undefined when it failed (`error` says
 * why). `busy` disables the buttons, so a double tap cannot send twice. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (x) {
      setError(errorText(x));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
