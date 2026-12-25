"use client";
// Small parts the AI screens share: one "busy, then done or why not" runner, a card section, and a people search.
import { useId, useState, type ReactNode } from "react";
import type { Candidate } from "@/lib/api/agents";
import { useApi } from "@/lib/useApi";

export const errorText = (e: unknown) => (e instanceof Error && e.message ? e.message : "That did not work. Try again.");

export function useRun() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState("");
  async function run(fn: () => Promise<unknown>, message = ""): Promise<boolean> {
    setBusy(true);
    setError(null);
    setDone("");
    try {
      await fn();
      setDone(message);
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, done, run };
}

export function Outcome({ error, done }: { error: string | null; done: string }) {
  return (
    <>
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      <p role="status" className={done ? "notice flush" : "sr-only"}>{done}</p>
    </>
  );
}

export function Card({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  const id = useId();
  return (
    <section className="card stack" aria-labelledby={id}>
      <h2 id={id} className="flush">{title}</h2>
      {note && <p className="small muted flush">{note}</p>}
      {children}
    </section>
  );
}

/** Find people by name; only those the server offers can be picked. `picked` holds whole rows, so names stay shown. */
export function PeopleSearch({ label, search, picked, onChange, max = 1 }: {
  label: string; search: (q: string) => Promise<Candidate[]>; picked: Candidate[]; onChange: (p: Candidate[]) => void; max?: number;
}) {
  const id = useId();
  const [q, setQ] = useState("");
  const found = useApi(() => search(q.trim()), [q.trim()]);
  const rest = (found.data ?? []).filter((c) => !picked.some((p) => p.user_id === c.user_id)).slice(0, 8);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {picked.length > 0 && (
        <ul className="row plain" aria-label="Picked">
          {picked.map((p) => (
            <li key={p.user_id}>
              <button type="button" className="btn btn-sm" onClick={() => onChange(picked.filter((x) => x.user_id !== p.user_id))} aria-label={`Remove ${p.name}`}>{p.name} ✕</button>
            </li>
          ))}
        </ul>
      )}
      {picked.length < max && (
        <>
          <input id={id} type="search" value={q} placeholder="Type a name" autoComplete="off" onChange={(e) => setQ(e.target.value)} />
          {found.error ? <p className="small alert-error-text flush">{found.error}</p>
            : found.data && rest.length === 0 ? <p className="small muted flush">{q ? "No one by that name can take part." : "No one can take part yet. They need to be connected or share a group with you, with AI turned on."}</p>
              : (
                <ul className="row plain">
                  {rest.map((c) => (
                    <li key={c.user_id}>
                      <button type="button" className="btn btn-sm btn-ghost" onClick={() => { onChange([...picked, c]); setQ(""); }}>Add {c.name}</button>
                    </li>
                  ))}
                </ul>
              )}
        </>
      )}
    </div>
  );
}
