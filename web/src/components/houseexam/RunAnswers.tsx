"use client";
import { useState } from "react";
import { houseExam, type ExamRun, type RunAnswer } from "@/lib/api/houseExam";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { SegmentedControl } from "@/components/kit";
import { pct, plural, useAct } from "./parts";

const MARKED: Record<string, string> = { person: "marked by a person", exact: "marked by rule", numeric: "marked by rule", judge: "marked by AI", local_judge: "marked by AI on your own server", waiting: "not marked yet" };
const markWord = (s: number) => (s >= 0.75 ? "Right" : s >= 0.5 ? "Mostly right" : s > 0 ? "Mostly wrong" : "Wrong");

function AnswerCard({ examId, run, row, onRun }: { examId: string; run: ExamRun; row: RunAnswer; onRun: (r: ExamRun) => void }) {
  const [score, setScore] = useState(row.score);
  const [changing, setChanging] = useState(row.score === null);
  const { busy, act, error } = useAct();
  const locked = run.self_reported && row.score !== null;
  async function mark(v: number) {
    const r = await act(() => houseExam.grade(examId, run.id, row.item_id, v));
    if (r) { setScore(v); setChanging(false); onRun(r); }
  }
  return (
    <li className="card stack">
      <p className="ait-text"><strong>{row.content?.question ?? "The text of this question is no longer available."}</strong></p>
      <div className="ait-pair">
        <div><span className="ait-label">Your right answer</span><p className="ait-text">{row.content?.reference ?? "Not available"}</p>
          {row.content?.rubric && <p className="small muted ait-text">Must contain: {row.content.rubric}</p>}</div>
        <div><span className="ait-label">The model&rsquo;s answer</span><p className="ait-text">{row.answer ?? "Not kept for this run"}</p></div>
      </div>
      {error}
      <div className="row" role="status">
        {score !== null && <span><strong>{markWord(score)}</strong> <span className="small muted">({pct(score)}{score === row.score && MARKED[row.graded_by] ? `, ${MARKED[row.graded_by]}` : ""})</span></span>}
        {!changing && !locked && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setChanging(true)}>Change mark</button>}
      </div>
      {changing && !locked && (
        <div className="row" role="group" aria-label="Your mark">
          {([[1, "Right"], [0.5, "Half right"], [0, "Wrong"]] as const).map(([v, label]) => (
            <button key={v} type="button" className="btn btn-sm" disabled={busy} onClick={() => void mark(v)}>{label}</button>
          ))}
        </div>
      )}
    </li>
  );
}

/** Every answer of a run, or only those that wait for a person. */
export function RunAnswers({ examId, run, onRun }: { examId: string; run: ExamRun; onRun: (r: ExamRun) => void }) {
  const [waiting, setWaiting] = useState(run.progress.waiting > 0);
  const [offset, setOffset] = useState(0);
  const list = useApi(() => houseExam.answers(examId, run.id, waiting, offset), [examId, run.id, waiting, offset]);
  const next = () => { if (waiting) list.reload(); else setOffset(offset + 20); };  // marked ones have left the waiting list
  return (
    <div className="stack">
      {run.progress.waiting > 0 && <p>{plural(run.progress.waiting, "answer")} {run.progress.waiting === 1 ? "waits" : "wait"} for a mark. The score appears when all are marked. Any member can do it.</p>}
      <SegmentedControl size="sm" label="Which answers" value={waiting ? "waiting" : "all"} onChange={(v) => { setWaiting(v === "waiting"); setOffset(0); }}
        options={[{ value: "waiting", label: "To mark" }, { value: "all", label: "All answers" }]} />
      <Async state={list}>
        {(d) => d.items.length === 0 ? <EmptyState k="done" text={waiting ? "Nothing left to mark." : "No answers yet."} compact /> : (
          <>
            <ul className="ait-list" aria-label={waiting ? "Answers to mark" : "All answers"}>
              {d.items.map((r) => <AnswerCard key={r.item_id} examId={examId} run={run} row={r} onRun={onRun} />)}
            </ul>
            <div className="row">
              {offset > 0 && <button type="button" className="btn btn-sm" onClick={() => setOffset(Math.max(0, offset - 20))}>Earlier</button>}
              {offset + d.items.length < d.total && <button type="button" className="btn btn-sm" onClick={next}>{waiting ? "Next answers" : "More answers"}</button>}
            </div>
          </>
        )}
      </Async>
    </div>
  );
}
