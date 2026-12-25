"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { BottomSheet } from "@/components/kit";
import { ApiError } from "@/lib/api/http";
import { formatDay } from "@/lib/format";
import { PAGE, type Warning } from "./client";

export const LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
export const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");

/** For acting on a question in the inbox: it may have been ended, deleted or reworded while it was on screen. */
export const gone = (e: unknown) => (e instanceof ApiError && e.status === 404
  ? "The asker ended or withdrew this question, so nothing more is taken. Reload to update the list." : errText(e));

/** A date the API sends without a time ("2026-01-31"): noon, so that no time zone moves it to the day before. */
export const day = (d: string | null | undefined) => (d ? formatDay(`${d}T12:00:00`) : "");

export function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

/** Asks for a second look when a text seems to name a paper, a person or a group. */
export function WordingSheet({ warnings, sendLabel, busy, onReword, onSend }: {
  warnings: Warning[] | null; sendLabel: string; busy: boolean; onReword: () => void; onSend: () => void;
}) {
  return (
    <BottomSheet open={!!warnings} onClose={onReword} title="Check your wording"
      description="Agora looks for common patterns, so this can be wrong. You decide."
      footer={<div className="row">
        <button type="button" className="btn btn-primary" onClick={onReword}>Change the wording</button>
        <button type="button" className="btn" disabled={busy} onClick={onSend}>{busy ? "Sending…" : sendLabel}</button>
      </div>}>
      <ul className="stack" style={{ paddingLeft: 20, margin: 0 }}>{(warnings ?? []).map((w) => <li key={w.code}>{w.message}</li>)}</ul>
    </BottomSheet>
  );
}

/** Pages of a list that sends plain arrays: a full page means there may be more. `key` starts over. */
export function usePages<T extends { id: string }>(load: (offset: number) => Promise<T[]>, key: string) {
  const [items, setItems] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = useRef(0);
  const loadRef = useRef(load);
  useEffect(() => { loadRef.current = load; });
  const fetchFrom = async (offset: number, fresh: boolean) => {
    const id = ++run.current;
    setBusy(true);
    try {
      const rows = await loadRef.current(offset);
      if (id !== run.current) return;
      setItems((old) => (fresh ? rows : [...(old ?? []), ...rows.filter((r) => !(old ?? []).some((o) => o.id === r.id))]));
      setMore(rows.length === PAGE);
      setError(null);
    } catch (e) {
      if (id === run.current) setError(errText(e));
    } finally {
      if (id === run.current) setBusy(false);
    }
  };
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- another group: never show the previous one's rows
    setItems(null);
    void fetchFrom(0, true);
  }, [key]);
  return { items, error, more, busy, reload: () => fetchFrom(0, true), loadMore: () => fetchFrom(items?.length ?? 0, false),
    replace: (row: T) => setItems((old) => (old ?? []).map((r) => (r.id === row.id ? row : r))),
    drop: (id: string) => setItems((old) => (old ?? []).filter((r) => r.id !== id)) };
}

export function LoadMore({ show, busy, onClick }: { show: boolean; busy: boolean; onClick: () => void }) {
  if (!show) return null;
  return <button type="button" className="btn" style={{ marginTop: 12 }} disabled={busy} onClick={onClick}>{busy ? "Loading…" : "Show more"}</button>;
}

export function RadioSet<V extends string>({ legend, name, options, value, onChange }: {
  legend: string; name: string; options: readonly { value: V; label: ReactNode }[]; value: V | ""; onChange: (v: V) => void;
}) {
  return (
    <fieldset>
      <legend>{legend}</legend>
      <div className="stack" style={{ gap: 4 }}>
        {options.map((o) => (
          <label key={o.value} className="check" style={{ minHeight: 44, alignItems: "center" }}>
            <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} style={{ marginTop: 0 }} />
            <span>{o.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
