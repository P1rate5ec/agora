"use client";
import { useId, useState, type FormEvent } from "react";
import { frontdesk, type Desk, type DeskQuestion } from "@/lib/api/frontdesk";
import { useAction } from "@/lib/useAction";
import { WhoSeesChoice } from "./WhoSees";

/** Write (or correct) an answer; optionally show it on the page and keep it as a note. `fromDraft`: it starts from the
 * AI's draft, and the reader is told so. */
export function AnswerForm({ desk, q, initial, fromDraft = false, onSent, onCancel }: {
  desk: Desk; q: DeskQuestion; initial: string; fromDraft?: boolean; onSent: (q: DeskQuestion) => void; onCancel: () => void;
}) {
  const id = useId();
  const replace = q.status === "resolved" || q.status === "answered";
  const [text, setText] = useState(initial);
  const [publish, setPublish] = useState(q.published);
  const [keep, setKeep] = useState(false);
  const [quotable, setQuotable] = useState(false);
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await act.run(() => frontdesk.answer(desk.id, q.id, { text: text.trim(), publish, save_as_note: keep, quotable: keep && quotable, replace, from_draft: fromDraft }));
    if (r) onSent(r);
  }
  return (
    <form className="stack" onSubmit={submit} aria-label={replace ? "Correct the answer" : "Answer this question"}>
      <div className="field">
        <label htmlFor={`${id}-t`}>Your answer</label>
        <textarea id={`${id}-t`} rows={5} required maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
      </div>
      {fromDraft && <p className="small muted">The reader is told that this was written with AI help and approved by the author.</p>}
      {!(replace && q.published) && (
        <label className="check"><input type="checkbox" checked={publish} onChange={(e) => setPublish(e.target.checked)} /> <span>Show question and answer on the public page</span></label>
      )}
      <label className="check"><input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} /> <span>Keep as a note for next time</span></label>
      {keep && <WhoSeesChoice quotable={quotable} onChange={setQuotable} ai={Boolean(desk.ai_answers)} />}
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary btn-sm" disabled={act.busy || !text.trim()}>{act.busy ? "Sending…" : replace ? "Save the correction" : "Send answer"}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
