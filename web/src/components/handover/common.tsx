"use client";
import { useState } from "react";

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

/** Runs one request at a time and keeps its error to show in place. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

export function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

/** Member-written text shown as written (never as HTML). */
export function Prose({ text, label }: { text: string; label: string }) {
  return <div role="region" aria-label={label} style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{text}</div>;
}

export const PLAIN_LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
export const DIVIDED = (i: number) => ({ borderTop: i ? "1px solid var(--border)" : undefined, paddingTop: i ? 12 : 0 });
