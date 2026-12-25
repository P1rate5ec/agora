"use client";
import { useRef, useState } from "react";

/** One action at a time for the Blind Spot Report, Making Of and Folklore screens: busy state, the server's sentence
 * on failure, and a short confirmation for the live region. A second click while one is running does nothing. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState("");
  const running = useRef(false);
  async function run(fn: () => Promise<unknown>, ok = ""): Promise<boolean> {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setError(null);
    setDone("");
    try {
      await fn();
      setDone(ok);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, error, done, run };
}
