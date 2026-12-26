"use client";
// Short notes between the members of a loop that is on (or was), to agree on times and details.
import { useState } from "react";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { When } from "@/lib/format/When";
import { favorApi } from "./api";
import { errorText } from "./words";
import s from "./favor.module.css";
import { ReportContent } from "@/components/ReportContent";

export function LoopNotes({ loopId, open }: { loopId: string; open: boolean }) {
  const notes = useApi(() => favorApi.notes(loopId), [loopId]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // A loop that is over takes no new notes: with none written there is nothing to show.
  if (!open && notes.data?.length === 0) return null;
  return (
    <div className="stack">
      <h3>Notes to each other</h3>
      <Async state={notes} skeleton="row" empty={(d) => d.length === 0}
        emptyState={<p className="muted small">No notes yet. Agree on when and how here.</p>}>
        {(d) => (
          <ul className={s.plain} aria-label="Notes">
            {d.map((n) => (
              <li key={n.id} className={s.note}>
                <p className="small muted flush"><strong>{n.name}</strong> · <When at={n.created_at} /></p>
                <p className="flush">{n.body}</p>
                <div><ReportContent surface="favorloops:message" id={n.id} what="this note" /></div>
              </li>
            ))}
          </ul>
        )}
      </Async>
      {open && (
        <form className="stack" onSubmit={async (e) => {
          e.preventDefault();
          if (!text.trim()) return;
          setBusy(true);
          setError("");
          try {
            notes.setData(await favorApi.write(loopId, text.trim()));
            setText("");
          } catch (err) {
            setError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}>
          <div className="field">
            <label htmlFor={`note-${loopId}`}>Write a note</label>
            <textarea id={`note-${loopId}`} rows={2} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          </div>
          {error && <p className="alert alert-error" role="alert">{error}</p>}
          <div className="row"><button type="submit" className="btn btn-sm" disabled={busy || !text.trim()}>{busy ? "Sending…" : "Send note"}</button></div>
        </form>
      )}
    </div>
  );
}
