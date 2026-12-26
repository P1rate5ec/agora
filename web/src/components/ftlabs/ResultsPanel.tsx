"use client";
import Link from "next/link";
import { useId, useState } from "react";
import { ftlabs, type Engagement, type ExamResult, type LabOptions, type TrainingJob } from "@/lib/api/ftlabs";
import { useApi } from "@/lib/useApi";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async, timeAgo } from "@/components/ui";
import { CardTitle, Select } from "@/components/kit";
import { percent } from "./labels";
import { Files } from "./TrainingPanel";
import { ActError, useAct, type Act } from "./useAct";
import s from "./ftlabs.module.css";

const SIDE = { group: "the group", lab: "the lab" } as const;

/** One linked result: who vouches for it, and the other side's answer. */
function Linked({ e, v, act }: { e: Engagement; v: ExamResult; act: Act }) {
  const other = v.side === "group" ? "lab" : "group";
  return (
    <>
      <p className="small muted flush">{v.status === "waiting" ? `Added by ${v.by} for ${SIDE[v.side]}. Someone from ${SIDE[other]} has to confirm that this run tested this model.`
        : v.status === "refused" ? `Refused by ${v.answered_by}: ${v.answer_note}` : `${v.by} and ${v.answered_by} both say that this run tested this model.`}</p>
      {v.can_answer && (
        <div className="row">
          <ConfirmButton danger={false} label="Yes, this model was tested" yesLabel="Confirm" question="Do you know that this run used this model's files? Your name is kept with the answer."
            onConfirm={async () => { await act.run(() => ftlabs.answerResult(e.id, v.id, true), "Result confirmed"); }} />
          <AskButton label="No" prompt="Why does it not belong to this model?" submitLabel="Refuse" required className="" onSubmit={async (why) => { await act.run(() => ftlabs.answerResult(e.id, v.id, false, why), "Result refused"); }} />
        </div>
      )}
    </>
  );
}

/** The agreed exam: run it under this model's name, then pick the run. */
function ExamCheck({ e, j, act, available }: { e: Engagement; j: TrainingJob; act: Act; available: boolean }) {
  const runs = useApi(() => ftlabs.examRuns(e.id, j.id), [e.id, j.id]);
  const recorded = new Map(e.evals.filter((v) => v.job_id === j.id && v.current && v.status !== "refused").map((v) => [v.run_id, v]));
  if (!available) return <p className="notice" role="note">House Exam is switched off right now. The lab can propose a plan where the group checks the model itself.</p>;
  return (
    <>
      <p className="flush">The model has to score {percent(e.acceptance.threshold)} or more on the agreed exam. Run the exam in <Link href="/house-exam">House Exam</Link> and type this as the model&rsquo;s name.</p>
      <p className="flush"><code className={s.code}>{j.model_tag}</code></p>
      <p className="small muted flush">House Exam cannot see which files answered. So one person from the group and one from the lab both confirm the result.</p>
      <Async state={runs} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">No run of this exam yet.</p>} skeleton="line">
        {(rows) => (
          <ul className={s.list} aria-label="Exam runs">
            {rows.map((r) => {
              const v = recorded.get(r.id);
              return (
                <li key={r.id}>
                  <div className={s.row}>
                    <span><strong>{percent(r.score)}</strong> <span className="small muted">{r.model_label === j.model_tag ? "this model" : r.model_label} · {timeAgo(r.created_at)}</span></span>
                    {v ? <span className="tag">{v.passed ? "Passed" : "Not passed"}{v.status === "waiting" ? ", to confirm" : ""}</span>
                      : !r.why_not && e.you_can.add_result && <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void act.run(() => ftlabs.addResult(e.id, r.id, j.id), "Result added. The other side confirms it.")}>Use this result</button>}
                  </div>
                  {v && <Linked e={e} v={v} act={act} />}
                  {r.why_not && <p className="small muted flush">Does not count. {r.why_not}</p>}
                </li>
              );
            })}
          </ul>
        )}
      </Async>
      {e.evals.filter((v) => v.job_id === j.id && v.current && v.status === "refused").map((v) => <p key={v.id} className="small muted flush">A result of {percent(v.score)} was refused by {v.answered_by}: {v.answer_note}</p>)}
      <div><button type="button" className="btn btn-sm btn-ghost" onClick={runs.reload} disabled={runs.fetching}>Look for new runs</button></div>
    </>
  );
}

/** Check the finished model, then accept it or ask for changes. Only group admins decide. */
export function ResultsPanel({ e, options, reload }: { e: Engagement; options: LabOptions; reload: () => void }) {
  const id = useId();
  const act = useAct(reload);
  const done = e.jobs.filter((j) => j.status === "succeeded" && (!e.base_model || j.spec.base_model === undefined || j.spec.base_model === e.base_model));
  const [picked, setPicked] = useState("");
  const [note, setNote] = useState("");
  if (e.status !== "trained" || !done.length) return null;
  const j = done.find((x) => x.id === picked) ?? done.at(-1)!;
  const manual = e.acceptance.mode === "manual";
  const ready = e.ready_to_accept.includes(j.id);
  const noteOk = !manual || note.trim().length >= 10;
  const can = e.you_can;
  return (
    <section className="card stack" aria-label="Check the model">
      <CardTitle as="h2">Check the model</CardTitle>
      {j.practice && <p className="notice" role="note">Practice mode: there is no real model, but you can try every step.</p>}
      {done.length > 1 && (
        <div className="field"><label htmlFor={`${id}-j`}>Model</label>
          <Select id={`${id}-j`} value={j.id} onChange={setPicked} options={done.map((x) => ({ value: x.id, label: `From run ${e.jobs.indexOf(x) + 1}` }))} /></div>
      )}
      <Files e={e} j={j} act={act} />
      {manual ? (can.decide ? (
        <div className="field">
          <label htmlFor={`${id}-n`}>How did your group check it?</label>
          <textarea id={`${id}-n`} rows={3} maxLength={2000} value={note} onChange={(x) => setNote(x.target.value)} aria-describedby={`${id}-nh`} />
          <p id={`${id}-nh`} className="hint">One sentence is enough. It is kept with the project.</p>
        </div>
      ) : <p className="muted flush">A group admin tries the model and decides.</p>) : <ExamCheck key={j.id} e={e} j={j} act={act} available={options.exam_available} />}
      {can.decide && (
        <div className="row">
          <ConfirmButton danger={false} className="btn-primary" label="Accept the model" yesLabel="Accept" disabled={!ready || !noteOk || act.busy}
            question={e.deal_id ? "Accept this model? This does not pay anyone: both sides sign off on the payment deal itself." : "Accept this model for your group?"}
            onConfirm={async () => { await act.run(() => ftlabs.accept(e.id, { job_id: j.id, weights_sha256: j.result.weights_sha256 ?? "", note: note.trim() }), "Model accepted"); }} />
          <AskButton label="Ask for changes" prompt="What is missing?" submitLabel="Send" required className="" onSubmit={async (text) => { await act.run(() => ftlabs.requestChanges(e.id, text), "Sent to the lab"); }} />
        </div>
      )}
      {can.decide && !ready && !manual && <p className="small muted flush">You can accept the model once it has passed the exam and both the group and the lab have confirmed the result.</p>}
      <ActError act={act} />
    </section>
  );
}
