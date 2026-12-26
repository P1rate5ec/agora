"use client";
import { useState } from "react";
import { referee, type RefereeInfo, type RefereeSession } from "@/lib/api/referee";
import { useApi } from "@/lib/useApi";
import { When } from "@/lib/format/When";
import { ConfirmButton } from "@/components/Confirm";
import { ActionError, Deadline, Fingerprint, History, Steps, Turn, useAction } from "@/components/trustchecks/parts";
import { QuestionRows, useQuestions } from "./QuestionRows";
import { ANSWERS, HISTORY, myName, otherName } from "./words";
import { ReportContent } from "@/components/ReportContent";

type Props = { s: RefereeSession; onChange: (s: RefereeSession) => void };
const LIMITS = { max_questions: 5, max_question_chars: 300, max_secret_chars: 20_000 };

export function RefereeDetail({ s, onChange }: Props) {
  const info = useApi(() => referee.info(), []).data;
  const history = useApi(() => referee.history(s.session_id), [s.session_id, s.status, s.version, s.approved_by_sides.length, s.secrets_submitted.length]);
  const open = s.status === "proposed" || s.status === "approved";
  const { busy, error, act } = useAction();
  return (
    <div className="stack" style={{ gap: 16 }}>
      {open && <Steps items={["Agree the questions", "Add both texts", "Read the answers"]} at={s.status === "proposed" ? 0 : 1} />}
      {s.status === "proposed" && <Agree s={s} onChange={onChange} />}
      {s.status === "approved" && <AddText s={s} onChange={onChange} info={info} />}
      {s.status === "done" && <Answers s={s} demo={info?.where === "demo"} />}
      {s.status === "cancelled" && <Turn yours={false} title="This check was cancelled"><p>No answers were given. Any text that had been added was erased.</p></Turn>}
      {s.status === "expired" && <Turn yours={false} title="This check ran out of time"><p>No answers were given. Any text that had been added was erased. You can propose it again.</p></Turn>}
      {open && <Questions s={s} onChange={onChange} info={info} />}
      {s.purpose && <section className="card stack"><h2 className="kit-card-title">What it is for</h2><p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{s.purpose}</p></section>}
      <div><ReportContent surface="referee:session" id={s.session_id} what="this session" /></div>
      {open && (
        <div className="stack">
          <Deadline at={s.expires_at} />
          <ActionError error={error} />
          {s.can_cancel && <div><ConfirmButton label="Cancel this check" question="Cancel for both sides? Any text already added is erased." yesLabel="Yes, cancel it"
            disabled={busy} onConfirm={async () => { await act(async () => onChange(await referee.cancel(s.session_id)), "Cancelled"); }} /></div>}
        </div>
      )}
      {!!history.data?.length && <details className="card"><summary>History</summary><div style={{ marginTop: 8 }}><History items={history.data} words={HISTORY} /></div></details>}
    </div>
  );
}

function Agree({ s, onChange }: Props) {
  const { busy, error, act } = useAction();
  if (!s.can_act) return <Turn yours={false} title="The admins are agreeing the questions"><p>Only an admin of your group can agree or change them.</p></Turn>;
  if (!s.your_turn) return <Turn yours={false} title={`Waiting for ${otherName(s)}`}><p>You agreed to the questions below. {otherName(s)} still has to agree or suggest other ones. We will let you know.</p></Turn>;
  return (
    <Turn yours title="Your turn: do you agree to these questions?">
      <p>{otherName(s)} will learn the answers to exactly these questions, and so will you. Nothing else about either text is shown.</p>
      <ActionError error={error} />
      <div className="row"><button type="button" className="btn btn-primary" disabled={busy} onClick={() => void act(async () => onChange(await referee.approve(s.session_id, s.version)), "You agreed to the questions")}>{busy ? "Saving…" : "Agree to these questions"}</button></div>
    </Turn>
  );
}

function AddText({ s, onChange, info }: Props & { info?: RefereeInfo }) {
  const [text, setText] = useState("");
  const { busy, error, act } = useAction();
  const max = info?.max_secret_chars ?? LIMITS.max_secret_chars;
  if (!s.can_act) return <Turn yours={false} title="The admins are adding the texts"><p>Only an admin of your group can add its text.</p></Turn>;
  if (!s.your_turn) {
    return (
      <Turn yours={false} title={`Waiting for ${otherName(s)}`}>
        <p>Your text is stored encrypted. When {otherName(s)} adds theirs, the referee answers at once and both texts are erased.</p>
        {s.my_secret && <Fingerprint value={s.my_secret.sha256} label="Fingerprint of your text" />}
      </Turn>
    );
  }
  const last = s.waiting_for.length === 1;
  return (
    <Turn yours title="Your turn: add your private text">
      <p>{otherName(s)} never sees this text. {last ? "As soon as you send it, the referee answers the questions and erases both texts." : "It waits, encrypted, until the other side adds theirs."} You cannot change it afterwards.</p>
      <div className="field"><label htmlFor="ref-text">Private text for {myName(s) === "You" ? "your side" : myName(s)}</label>
        <textarea id="ref-text" rows={8} maxLength={max} value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" spellCheck={false} aria-describedby="ref-text-n" />
        <p id="ref-text-n" className="small muted">{text.length.toLocaleString("en")} of {max.toLocaleString("en")} characters</p>
      </div>
      <ActionError error={error} />
      <div className="row">
        <ConfirmButton className="btn-primary" danger={false} label={busy ? "Sending…" : "Send my text"} yesLabel="Yes, send it" disabled={busy || !text.trim()}
          question={last ? "Send it and get the answers now? This cannot be undone." : "Send this text? You cannot change it afterwards."}
          onConfirm={async () => { if (await act(async () => onChange(await referee.submit(s.session_id, text)))) setText(""); }} />
      </div>
    </Turn>
  );
}

function Questions({ s, onChange, info }: Props & { info?: RefereeInfo }) {
  const [editing, setEditing] = useState(false);
  return (
    <section className="card stack">
      <h2 className="kit-card-title">Questions</h2>
      {editing ? <EditQuestions s={s} info={info} onDone={(n) => { setEditing(false); if (n) onChange(n); }} /> : (
        <>
          <ol style={{ margin: 0, paddingLeft: 20 }}>{s.questions.map((q) => <li key={q.id} style={{ overflowWrap: "anywhere" }}>{q.text}</li>)}</ol>
          {s.can_edit_questions && <div><button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Suggest other questions</button></div>}
        </>
      )}
    </section>
  );
}

function EditQuestions({ s, info, onDone }: { s: RefereeSession; info?: RefereeInfo; onDone: (n: RefereeSession | null) => void }) {
  const q = useQuestions(s.questions.map((x) => x.text));
  const { busy, error, act } = useAction();
  const save = () => act(async () => {
    if (!q.filled.length) throw new Error("Write at least one question.");
    if (!(await q.check())) throw new Error("Please change the marked questions.");
    onDone(await referee.editQuestions(s.session_id, q.filled));
  }, "Sent to the other side");
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <QuestionRows q={q} info={info ?? LIMITS} />
      <p className="small muted">The other side has to agree again after any change.</p>
      <ActionError error={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Suggest these"}</button>
        <button type="button" className="btn" onClick={() => onDone(null)}>Keep the old ones</button></div>
    </form>
  );
}

function Answers({ s, demo }: { s: RefereeSession; demo: boolean }) {
  return (
    <section className="card stack">
      <h2 className="kit-card-title">The referee&apos;s answers</h2>
      <dl className="stack" style={{ margin: 0 }}>
        {s.questions.map((q) => (
          <div key={q.id} className="spread">
            <dt style={{ overflowWrap: "anywhere", flex: "1 1 200px" }}>{q.text}</dt>
            <dd style={{ margin: 0 }}><strong>{ANSWERS[s.answers?.[q.id] ?? "cannot_say"]}</strong></dd>
          </div>
        ))}
      </dl>
      {s.output_valid === false && <p className="notice">The referee did not give a usable answer, so every question says “Cannot say”.</p>}
      <p className="small muted">Both sides see the same answers. They are a strong hint, not proof: they depend on what each side wrote.</p>
      {s.erased_at && <p className="small">Both texts were erased on <When at={s.erased_at} day />. Nobody can ask more questions about them.</p>}
      {demo && <p className="notice">This is a test server without a real referee. Do not rely on these answers.</p>}
    </section>
  );
}
