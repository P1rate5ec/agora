"use client";
import { useState } from "react";
import { errorText } from "@/components/settleit/parts";

/** Run one button action: busy while it runs, the server's plain message if it fails, a note if it worked. */
export function useAction() {
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<unknown>, done?: string): Promise<boolean> {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await fn();
      if (done) setNote(done);
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { run, busy, error, note };
}

export function ActionNote({ error, note }: { error: string | null; note: string | null }) {
  return (
    <>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      {note && <p role="status" className="small">{note}</p>}
    </>
  );
}
