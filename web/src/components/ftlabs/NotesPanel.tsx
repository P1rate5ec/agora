"use client";
import { useId, useState } from "react";
import { ftlabs, type Card, type Engagement } from "@/lib/api/ftlabs";
import { formatDay } from "@/lib/format";
import { CardTitle } from "@/components/kit";
import { ENDED } from "./labels";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";

const QUESTIONS: Record<Card["kind"], string[]> = {
  dataset: ["What is in the data", "How it was collected", "What is missing or skewed"],
  model: ["What the model is for", "Where it goes wrong", "Who should not use it"],
};
const TITLE: Record<Card["kind"], string> = { dataset: "About the data", model: "About the model" };

function Note({ e, kind, reload }: { e: Engagement; kind: Card["kind"]; reload: () => void }) {
  const id = useId();
  const act = useAct(reload);
  const latest = e.cards.filter((c) => c.kind === kind).at(-1);
  const [open, setOpen] = useState(false);
  const [v, setV] = useState<Record<string, string>>({});
  const names = [...new Set([...QUESTIONS[kind], ...Object.keys(latest?.content ?? {})])];
  const canWrite = !ENDED.includes(e.status);
  if (!latest && !canWrite) return null;
  return (
    <li>
      <div className={s.row}><strong>{TITLE[kind]}</strong>
        {canWrite && !open && <button type="button" className="btn btn-sm" aria-label={`${latest ? "Edit" : "Write"}: ${TITLE[kind]}`} onClick={() => { setV({ ...latest?.content }); setOpen(true); }}>{latest ? "Edit" : "Write"}</button>}</div>
      {!open && latest && <dl className="kv">{Object.entries(latest.content).map(([k, x]) => <div key={k}><dt>{k}</dt><dd className={s.text}>{x}</dd></div>)}</dl>}
      {!open && latest && <p className="small muted flush">{latest.author}, {formatDay(latest.at)}{latest.version > 1 ? ` · version ${latest.version}` : ""}</p>}
      {open && (
        <form className="stack" aria-label={TITLE[kind]} onSubmit={async (ev) => { ev.preventDefault(); if (await act.run(() => ftlabs.addCard(e.id, kind, v), "Saved")) setOpen(false); }}>
          {names.map((n, i) => (
            <div className="field" key={n}><label htmlFor={`${id}-${i}`}>{n}</label>
              <textarea id={`${id}-${i}`} rows={2} maxLength={4000} value={v[n] ?? ""} onChange={(x) => setV({ ...v, [n]: x.target.value })} /></div>
          ))}
          <ActError act={act} />
          <div className="row"><button className="btn btn-sm btn-primary" disabled={act.busy}>Save</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(false)}>Cancel</button></div>
        </form>
      )}
    </li>
  );
}

/** Short notes that travel with the project: what the data and the model are, and where they fall short. */
export function NotesPanel({ e, reload }: { e: Engagement; reload: () => void }) {
  if (ENDED.includes(e.status) && !e.cards.length) return null;
  return (
    <section className="card stack" aria-label="Notes">
      <CardTitle as="h2">Notes</CardTitle>
      <ul className={s.list}><Note e={e} kind="dataset" reload={reload} /><Note e={e} kind="model" reload={reload} /></ul>
    </section>
  );
}
