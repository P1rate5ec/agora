"use client";
import { useState } from "react";
import { PAGE } from "@/lib/api/passport";
import { useApi } from "@/lib/useApi";
import { errorText } from "./parts";

/** The first page through useApi, older ones on request. */
export function usePages<T extends { id: string }>(load: (offset: number) => Promise<T[]>, key: string) {
  const first = useApi(() => load(0), [key]);
  const [older, setOlder] = useState<{ rows: T[]; done: boolean }>({ rows: [], done: false });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const base = first.data ?? [];
  const seen = new Set(base.map((r) => r.id));
  const rows = [...base, ...older.rows.filter((r) => !seen.has(r.id))];
  const more = older.rows.length ? !older.done : base.length >= PAGE && !older.done;
  async function loadMore() {
    setBusy(true);
    setError(null);
    try {
      const next = await load(rows.length);
      setOlder((o) => ({ rows: [...o.rows, ...next], done: next.length < PAGE }));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function reload() {
    setOlder({ rows: [], done: false });
    first.reload();
  }
  return { first, rows, more, loadMore, busy, error, reload };
}
