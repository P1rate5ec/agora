"use client";
import { useState } from "react";
import { coldread, type AnswerKey, type Reading } from "@/lib/api/coldread";
import { useAction } from "@/lib/useAction";
import { CardTitle, toast } from "@/components/kit";
import { ReportReasonForm } from "@/components/ReportReasonForm";

/** One reader's four answers. The author never sees who wrote them. */
export function ReadingCard({ r, questions, onChange }: { r: Reading; questions: [AnswerKey, string][]; onChange: () => void }) {
  const act = useAction();
  const [open, setOpen] = useState<"thanks" | "report" | null>(null);
  const [note, setNote] = useState("");
  const mark = async (helpful: boolean) => {
    const out = await act.run(() => coldread.helpful(r.id, helpful, note.trim()));
    if (!out) return;
    setOpen(null);
    toast(!helpful ? "Noted. The reader is not told." : out.assist_created ? "Thanks sent, with your name." : "The reader hears that it helped.");
    onChange();
  };
  return (
    <article className="card stack" aria-label={r.label}>
      <div className="spread"><CardTitle>{r.ai ? "AI reader" : r.label}</CardTitle>{r.ai && <span className="tag tag-ai">AI, not a person</span>}</div>
      <dl className="kv">{questions.map(([k, q]) => <div key={k}><dt>{q}</dt><dd className="fd-text">{r.understood[k]}</dd></div>)}</dl>
      {r.terms_missed.length > 0 && <details className="small"><summary className="muted">Words of yours this reader did not mention ({r.terms_missed.length})</summary><p className="muted">{r.terms_missed.join(", ")}</p></details>}
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      {!r.ai && r.helpful !== null && <p className="small muted">{r.helpful ? "You said this helped." : "You said this did not help."}</p>}
      {!r.ai && open === "report" && <ReportReasonForm label={`Report ${r.label}`} onSend={(reason, d) => coldread.reportReading(r.id, reason, d)} onCancel={() => setOpen(null)}
        onDone={() => { toast("Reported. This person will not read for you again."); onChange(); }} />}
      {!r.ai && open === "thanks" && (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void mark(true); }} aria-label={`Thank ${r.label}`}>
          <div className="field">
            <label htmlFor={`cr-note-${r.id}`}>A few words of thanks (optional)</label>
            <textarea id={`cr-note-${r.id}`} rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} autoFocus />
            <p className="hint">This reader agreed to be thanked by name. They see your name, and may show your thanks on their profile.</p>
          </div>
          <div className="row"><button type="submit" className="btn btn-primary btn-sm" disabled={act.busy}>Send thanks</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(null)}>Cancel</button></div>
        </form>
      )}
      {!r.ai && open === null && (
        <div className="row">
          {r.helpful === null && <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => (r.can_thank_by_name ? setOpen("thanks") : void mark(true))}>This helped</button>}
          {r.helpful === null && <button type="button" className="btn btn-sm btn-ghost" disabled={act.busy} onClick={() => void mark(false)}>Not really</button>}
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen("report")}>Report</button>
        </div>
      )}
    </article>
  );
}
