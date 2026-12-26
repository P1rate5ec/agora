"use client";
// The case as whoever decides reads it: what was agreed, what was delivered, and what each side wrote.
import type { EscrowDisputeDetail } from "@/lib/api/staffEscrow";
import { formatAbsolute } from "@/lib/format";
import { PrintList } from "./parts";
import { cap, money, roleWord, stepWord } from "./words";

export function CaseText({ d }: { d: EscrowDisputeDetail }) {
  const notes = d.notes ?? [];
  return (
    <div className="stack">
      {d.deliverable && <p className="small flush"><strong>Agreed:</strong> {d.deliverable}</p>}
      <ul className="small flush" aria-label="Steps of the deal">
        {d.milestones.map((m) => (
          <li key={m.position}>{money(m.amount_minor, d.currency)} · {stepWord(m.state)}{m.description && ` · ${m.description}`}
            {m.delivery_note && <><br /><span className="muted">Delivered with: {m.delivery_note}</span></>}
            <PrintList prints={m.files ?? []} label={`Fingerprints of step ${m.position + 1}`} /></li>
        ))}
      </ul>
      {notes.length > 0 ? (
        <ol className="esc-notes" aria-label="What was written">
          {notes.map((n, i) => <li key={i}><p className="small muted flush">{cap(roleWord(n.role))}, {formatAbsolute(n.at)}</p><blockquote className="small esc-quote">{n.text}</blockquote><PrintList prints={n.file_hashes} label={`Fingerprints of note ${i + 1}`} /></li>)}
        </ol>
      ) : d.statement ? <blockquote className="small esc-quote">{d.statement}</blockquote>
        : <p className="small muted flush">The statement is kept with the governance case, not here.</p>}
    </div>
  );
}
