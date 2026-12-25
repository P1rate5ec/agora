"use client";
import { useRef, useState } from "react";
import { toast } from "@/components/kit";

export interface Act { busy: boolean; error: string | null; run: (fn: () => Promise<unknown>, done?: string) => Promise<boolean> }

/** Runs one action at a time, says how it went, then calls `after` (usually: load the project again). */
export function useAct(after?: () => void): Act {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const going = useRef(false);
  async function run(fn: () => Promise<unknown>, done?: string): Promise<boolean> {
    if (going.current) return false;
    going.current = true;
    setBusy(true);
    setError(null);
    try {
      await fn();
      if (done) toast({ message: done, tone: "success" });
      after?.();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work. Try again.");
      return false;
    } finally {
      going.current = false;
      setBusy(false);
    }
  }
  return { busy, error, run };
}

export function ActError({ act }: { act: Act }) {
  return act.error ? <p role="alert" className="alert alert-error">{act.error}</p> : null;
}
