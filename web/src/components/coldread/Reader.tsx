"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { coldread, type AnswerKey, type Answers, type Read } from "@/lib/api/coldread";
import { useAction } from "@/lib/useAction";
import { useFeatureOff } from "@/lib/useFeatures";
import { ConfirmButton } from "@/components/Confirm";
import { ReportReasonForm } from "@/components/ReportReasonForm";
import "@/styles/desks.css";

const KEYS: AnswerKey[] = ["about", "found", "matters", "confused"];
const EMPTY: Answers = { about: "", found: "", matters: "", confused: "" };
const draftKey = (id: string) => `agora.coldread.${id}`;

function loadDraft(id: string): Answers {
  try {
    const v = JSON.parse(sessionStorage.getItem(draftKey(id)) ?? "{}") as Partial<Answers>;
    return Object.fromEntries(KEYS.map((k) => [k, typeof v[k] === "string" ? v[k] : ""])) as Answers;
  } catch {
    return EMPTY;
  }
}
function saveDraft(id: string, a: Answers | null): void {
  try {
    if (a) sessionStorage.setItem(draftKey(id), JSON.stringify(a));
    else sessionStorage.removeItem(draftKey(id));
  } catch { /* storage unavailable */ }
}

/** One read: the text while the server's 60 seconds run, then four questions. `seconds_left` comes from the server, so
 * a reload goes on where it was and never gives more time. The reader's words survive a reload too (this tab only). */
export function Reader({ read, onDone, now = Date.now }: { read: Read; onDone: (said: string) => void; now?: () => number }) {
  const [end] = useState(() => now() + read.seconds_left * 1000);
  const [left, setLeft] = useState(read.seconds_left);
  const [report, setReport] = useState(false);
  const over = left <= 0;
  useEffect(() => {
    if (over) return;
    const t = setInterval(() => setLeft(Math.max(0, Math.ceil((end - now()) / 1000))), 250);
    return () => clearInterval(t);
  }, [end, now, over]);
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => { head.current?.focus(); }, [over]);

  return (
    <div className="stack">
      {over ? <AnswerForm read={read} headRef={head} onDone={onDone} /> : (
        <section className="card stack" aria-label="The abstract" onCopy={(e) => e.preventDefault()} onContextMenu={(e) => e.preventDefault()}>
          <div className="spread">
            <h2 ref={head} tabIndex={-1}>{read.title || "Untitled"}</h2>
            <span className="cr-clock" role="timer" aria-label={`${left} seconds left`}>{left}<small> s</small></span>
          </div>
          <div className="progress" aria-hidden="true"><div style={{ width: `${(left / read.window_seconds) * 100}%` }} /></div>
          <p className="cr-paper fd-text">{read.text}</p>
          <p className="sr-only" role="status">{left <= 10 ? "10 seconds left" : left <= 30 ? "30 seconds left" : ""}</p>
          <p className="small muted">{read.notice}</p>
        </section>
      )}
      {report ? (
        <section className="card"><ReportReasonForm label="Report this abstract" onSend={(r, d) => coldread.reportAbstract(read.assignment_id, r, d)}
          onDone={() => { saveDraft(read.assignment_id, null); onDone("Reported. You will not be asked to read this author again."); }} onCancel={() => setReport(false)} /></section>
      ) : (
        <div className="row">
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setReport(true)}>Report this abstract</button>
          <Leave id={read.assignment_id} onDone={onDone} />
        </div>
      )}
    </div>
  );
}

function Leave({ id, onDone }: { id: string; onDone: (said: string) => void }) {
  const act = useAction();
  const leave = async (never: boolean) => {
    if (await act.run(async () => { await coldread.decline(id, never); return true; })) { saveDraft(id, null); onDone(never ? "Done. You will not be asked to read this author again." : "Passed on to someone else."); }
  };
  return (
    <>
      <ConfirmButton label="Stop here" danger={false} className="btn-sm btn-ghost" question="Leave without answering?" yesLabel="Leave" onConfirm={() => leave(false)} />
      <ConfirmButton label="Never this author again" danger={false} className="btn-sm btn-ghost" question="Leave, and never read this author again?" yesLabel="Leave" onConfirm={() => leave(true)} />
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
    </>
  );
}

function AnswerForm({ read, headRef, onDone }: { read: Read; headRef: React.RefObject<HTMLHeadingElement | null>; onDone: (said: string) => void }) {
  const id = read.assignment_id;
  const [a, setA] = useState<Answers>(() => loadDraft(id));
  const [thanks, setThanks] = useState(false);
  const noThanks = useFeatureOff("assists");
  const act = useAction();
  const set = (k: AnswerKey, v: string) => {
    const next = { ...a, [k]: v };
    setA(next);
    saveDraft(id, next);
  };
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await act.run(async () => { await coldread.answer(id, a, thanks); return true; })) {
      saveDraft(id, null);
      onDone("Thank you. The author can see what you understood.");
    }
  }
  return (
    <form className="card stack" onSubmit={submit} aria-label="What did you understand?">
      <h2 ref={headRef} tabIndex={-1}>What did you understand?</h2>
      <p className="small muted">The text is gone. Answer from memory, in your own words. A sentence each is enough, and &ldquo;no idea&rdquo; helps the author too.</p>
      {KEYS.map((k) => (
        <div key={k} className="field">
          <label htmlFor={`cr-${k}`}>{read.questions[k]}</label>
          <textarea id={`cr-${k}`} rows={2} required minLength={3} maxLength={2000} value={a[k]} onChange={(e) => set(k, e.target.value)} />
        </div>
      ))}
      {!noThanks && <label className="check"><input type="checkbox" checked={thanks} onChange={(e) => setThanks(e.target.checked)} />
        <span>The author may thank me by name<br /><span className="small muted">Only if my reading helps. Without this they never learn who I am.</span></span></label>}
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div><button type="submit" className="btn btn-primary" disabled={act.busy}>{act.busy ? "Sending…" : "Send to the author"}</button></div>
    </form>
  );
}
