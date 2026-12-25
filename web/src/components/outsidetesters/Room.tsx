"use client";
// The sealed room for a tester: open it, ask, read the answers. The words stay in this tab (lib/outsidetesters).
import { useId, useState } from "react";
import { outsideTesters, type ProgrammeDetail } from "@/lib/api/outsidetesters";
import { loadAsked, saveAsked, transcript, type Asked } from "@/lib/outsidetesters";
import { download } from "@/lib/browserCrypto";
import { formatClock } from "@/lib/format";
import { ConfirmButton } from "@/components/Confirm";
import { ErrorLine, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";

const MAX_QUESTION = 8000;
const EMPTY: Record<string, string> = { no_answer: "The system gave no answer.", withheld: "The answer was held back by the safety check." };

export function PracticeNote() {
  return <p className="notice" role="note">Practice mode: this server has no sealed room yet, so the system does not really run. Answers are placeholders and do not count as tests.</p>;
}

export function Room({ programme: p, reload, onWrite }: { programme: ProgrammeDetail; reload: () => void; onWrite: () => void }) {
  const id = useId();
  const [asked, setAsked] = useState<Asked[]>(() => loadAsked(p.id));
  const [question, setQuestion] = useState("");
  const act = useAct();
  const s = p.session;
  const keep = (list: Asked[]) => { setAsked(list); saveAsked(p.id, list); };
  async function ask() {
    const a = await outsideTesters.ask(p.id, s!.id, question);
    keep([...asked, { ...a, question }]);
    setQuestion("");
  }
  if (p.room === "unavailable") return <p className="notice" role="note">The sealed room is not running on this server, so the system cannot be tested at the moment.</p>;
  return (
    <div className="stack">
      {p.room === "practice" && <PracticeNote />}
      <p className="muted">You put questions to the system without getting its files. The owner does not see your questions, only those you attach to a finding. Agora keeps only fingerprints of them, so the words below stay in this browser tab until you close it.</p>
      {!s ? (p.can.includes("open_room")
        ? <div><button type="button" className="btn btn-primary" disabled={act.busy} onClick={() => void act.run(async () => { await outsideTesters.openRoom(p.id); reload(); })}>{act.busy ? "Opening…" : "Open the room"}</button></div>
        : <p>{p.target_ready ? "You cannot open the room now." : "The owner has not added the system yet."}</p>) : (
        <form className={css.form} aria-label="Ask the system" onSubmit={(e) => { e.preventDefault(); if (question.trim()) void act.run(ask); }}>
          <p className="muted" role="status">The room is open until {formatClock(s.expires_at)}.</p>
          <div className="field"><label htmlFor={`${id}-q`}>Your question</label>
            <textarea id={`${id}-q`} rows={4} required maxLength={MAX_QUESTION} value={question} onChange={(e) => setQuestion(e.target.value)} /></div>
          <div className="row">
            <button type="submit" className="btn btn-primary" disabled={act.busy || !question.trim()}>{act.busy ? "The system is answering…" : "Ask"}</button>
            <ConfirmButton label="Close the room" question="Close it? You can open a new one later." yesLabel="Close" danger={false} className="" onConfirm={async () => { await act.run(async () => { await outsideTesters.closeRoom(p.id, s.id); reload(); }); }} />
          </div>
        </form>)}
      <ErrorLine error={act.error} />
      {asked.length > 0 && (
        <section>
          <h2>Questions and answers</h2>
          <ol className={css.list} aria-label="Questions and answers">
            {[...asked].reverse().map((a) => (
              <li key={a.probe_id} className={css.item} style={{ padding: "12px 0" }}>
                <p className={css.text}><strong style={{ fontWeight: 500 }}>{a.question}</strong></p>
                <p className={css.text} style={{ marginTop: 6 }}>{EMPTY[a.status] ?? a.answer}</p>
                {a.status === "practice" && <span className={css.sub}>Practice</span>}
              </li>))}
          </ol>
          <div className="row" style={{ marginTop: 12 }}>
            <button type="button" className="btn btn-primary" onClick={onWrite}>Report a finding</button>
            <button type="button" className="btn" onClick={() => download(transcript(p.title, asked), "agora-test-notes.txt")}>Download</button>
            <ConfirmButton label="Clear" question="Clear these? Agora has no copy of the words." yesLabel="Clear" className="" danger={false} onConfirm={() => keep([])} />
          </div>
        </section>)}
    </div>
  );
}
