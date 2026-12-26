"use client";
import { useEffect, useRef, useState } from "react";
import { handover, type Handover, type Turn } from "@/lib/api/handover";
import { SwitchRow } from "@/components/kit";
import { errorText, PLAIN_LIST, DIVIDED, Problem, useAction } from "./common";

const SAVE_AFTER_MS = 800;

/** The open question, with the half-typed answer kept on the server. */
function Question({ h, turn, onChange }: { h: Handover; turn: Turn; onChange: (h: Handover) => void }) {
  const [text, setText] = useState(h.saved_answer);
  const [saved, setSaved] = useState<"" | "saving" | "saved" | string>("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pending = useRef<string | null>(null);
  const { busy, error, run } = useAction();

  function flush() {
    if (timer.current) clearTimeout(timer.current);
    const value = pending.current;
    pending.current = null;
    if (value === null) return;
    setSaved("saving");
    handover.save(h.id, turn.n, value).then(() => setSaved("saved"), (e) => setSaved(`Not saved: ${errorText(e)}`));
  }
  const flushRef = useRef(flush);
  useEffect(() => { flushRef.current = flush; });
  useEffect(() => () => flushRef.current(), []);  // leaving the page keeps what was typed

  function cancelSave() {
    if (timer.current) clearTimeout(timer.current);
    pending.current = null;
  }
  const submit = (fn: () => Promise<Handover>) => {
    cancelSave();
    void run(async () => onChange(await fn()));
  };
  return (
    <form className="stack" aria-label="Current question" onSubmit={(e) => {
      e.preventDefault();
      if (text.trim()) submit(() => handover.answer(h.id, turn.n, text.trim()));
    }}>
      <div className="field">
        <label htmlFor="ho-answer">{turn.kind === "followup" ? "Follow-up question" : `Question ${h.progress.answered + 1} of ${h.progress.total}`}</label>
        <p id="ho-question" style={{ margin: 0, fontSize: 17 }}>{turn.q}</p>
        <textarea id="ho-answer" aria-describedby="ho-question" rows={6} maxLength={5000} value={text}
          onChange={(e) => {
            setText(e.target.value);
            pending.current = e.target.value;
            if (timer.current) clearTimeout(timer.current);
            timer.current = setTimeout(() => flushRef.current(), SAVE_AFTER_MS);
          }}
          onBlur={() => flush()} />
      </div>
      <Problem text={error} />
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>{busy ? "Saving…" : "Save and continue"}</button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => submit(() => handover.skip(h.id, turn.n))}>Skip</button>
      </div>
      {/* Below the buttons: text appearing above them on blur would move them from under the pointer. */}
      <p className="small muted" role="status" style={{ margin: 0 }}>{saved === "saving" ? "Saving…" : saved === "saved" ? "Saved. You can leave and carry on later." : saved}</p>
    </form>
  );
}

function Answered({ h, turn, onChange }: { h: Handover; turn: Turn; onChange: (h: Handover) => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const { busy, error, run } = useAction();
  return (
    <div className="stack">
      <strong>{turn.q}</strong>
      {editing ? (
        <form className="stack" aria-label={`Change answer: ${turn.q}`} onSubmit={(e) => {
          e.preventDefault();
          void run(async () => { onChange(await handover.editAnswer(h.id, turn.n, text)); setEditing(false); });
        }}>
          <textarea aria-label="Your answer" rows={4} maxLength={5000} value={text} onChange={(e) => setText(e.target.value)} />
          <Problem text={error} />
          <div className="row">
            <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>Save</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="spread">
          <span className={turn.a ? undefined : "muted"} style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{turn.a || "Skipped"}</span>
          {h.status !== "declined" && (
            <button type="button" className="btn btn-sm btn-ghost" aria-label={`Change answer: ${turn.q}`}
              onClick={() => { setText(turn.a ?? ""); setEditing(true); }}>Change</button>
          )}
        </div>
      )}
    </div>
  );
}

export function Interview({ h, onChange }: { h: Handover; onChange: (h: Handover) => void }) {
  const { busy, error, run } = useAction();
  const open = h.current === null ? null : h.turns[h.current] ?? null;
  const done = h.turns.filter((t) => t.a !== null);
  return (
    <section className="card stack" aria-label="Questions">
      <h2>Questions</h2>
      <div>
        <progress aria-label="Questions answered" value={h.progress.answered} max={h.progress.total} style={{ width: "100%" }} />
        <p className="small muted" style={{ margin: 0 }}>{h.progress.answered} of {h.progress.total} answered</p>
      </div>
      {h.status !== "declined" && (
        <div className="stack">
          {h.ai.available ? (
            <SwitchRow id="ho-ai" label="Let AI ask follow-up questions and write the draft" checked={h.ai.allowed} disabled={busy}
              onChange={(e) => { const on = e.target.checked; void run(async () => onChange(await handover.setAi(h.id, on))); }} />
          ) : <p className="notice" role="note">{h.ai.reason} Your draft is built from your own answers.</p>}
          {h.ai.available && <p className="small muted">{h.ai.allowed
            ? "Your answers for this handover are sent to the AI. Turn this off at any time."
            : "Off: nothing you write here is sent to any AI."}</p>}
          <Problem text={error} />
        </div>
      )}
      {open ? <Question key={`${open.n}:${open.q}`} h={h} turn={open} onChange={onChange} />
        : h.status !== "declined" && <p role="status">You have been through every question. Make the draft below when you are ready.</p>}
      {done.length > 0 && (
        <details>
          <summary>Your answers ({done.length})</summary>
          <ul className="stack" style={{ ...PLAIN_LIST, marginTop: 12 }}>
            {done.map((t, i) => <li key={t.n} style={DIVIDED(i)}><Answered h={h} turn={t} onChange={onChange} /></li>)}
          </ul>
        </details>
      )}
    </section>
  );
}
