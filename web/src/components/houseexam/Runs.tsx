"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { houseExam, type ExamDetail, type ExamRun } from "@/lib/api/houseExam";
import { When } from "@/lib/format/When";
import type { ApiState } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { BottomSheet, Select, toast } from "@/components/kit";
import { RunAnswers } from "./RunAnswers";
import { RangeMark, RunStatusTag, isLive, plural, scoreText, sentence, useAct, type ExamTab } from "./parts";

function StartRun({ exam, onStarted, onClose }: { exam: ExamDetail; onStarted: () => void; onClose: () => void }) {
  const usable = exam.models.filter((m) => m.approved && m.available && m.kind !== "group_server");
  const [model, setModel] = useState(usable[0]?.id ?? "");
  const [agree, setAgree] = useState(false);
  const { busy, act, error } = useAct();
  const [ai, setAi] = useState(false);
  const chosen = usable.find((m) => m.id === model);
  // Marking shows the built-in AI the questions as well, so it needs the same approval as a model that takes the exam.
  const marker = chosen?.kind === "builtin" ? chosen : usable.find((m) => m.kind === "builtin");
  async function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    if (await act(() => houseExam.run(exam.id, model, String(fd.get("label") ?? "").trim(), ai && marker ? marker.id : ""))) onStarted();
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Run the exam">
      {error}
      <div className="field"><label htmlFor="rn-m">Model</label>
        <Select id="rn-m" value={model} onChange={(v) => { setModel(v); setAgree(false); }} options={usable.map((m) => ({ value: m.id, label: m.name }))} /></div>
      <div className="field"><label htmlFor="rn-l">Name for this run (optional)</label><input id="rn-l" name="label" type="text" maxLength={200} placeholder={chosen?.name} />
        <span className="small muted">For example the model&rsquo;s version and the month, so you can tell runs apart later.</span></div>
      {marker ? <label className="check"><input type="checkbox" checked={ai} onChange={(ev) => { setAi(ev.target.checked); setAgree(false); }} /> Let Agora&rsquo;s AI mark the written answers. It can be wrong; you can change every mark.</label>
        : <p className="small muted">People mark the written answers. Agora&rsquo;s AI can do it once a group admin allows it under Models.</p>}
      <label className="check"><input type="checkbox" checked={agree} onChange={(ev) => setAgree(ev.target.checked)} required /> I agree that {chosen?.name ?? "this model"} gets to see our {plural(exam.questions.approved, "question")}, without the right answers{ai && marker ? ", and that Agora\u2019s built-in AI reads the written ones with their right answers to mark them" : ""}. This cannot be taken back.</label>
      <div className="row"><button className="btn btn-primary" disabled={busy || !agree || !model}>{busy ? "Starting…" : "Start"}</button>
        <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button></div>
    </form>
  );
}

function RunCard({ exam, run, open, onToggle, onRun, refresh }: {
  exam: ExamDetail; run: ExamRun; open: boolean; onToggle: () => void; onRun: (r: ExamRun) => void; refresh: () => void;
}) {
  const { busy, act, error } = useAct();
  const ref = useRef<HTMLLIElement>(null);
  const first = useRef(open);
  useEffect(() => { if (first.current) ref.current?.scrollIntoView?.({ block: "start" }); }, []);  // opened from a notification
  const go = async (work: () => Promise<ExamRun>, msg: string) => { const r = await act(work, msg); if (r) onRun(r); };
  const { answered, total } = run.progress;
  const [lo, hi] = run.ci;
  return (
    <li ref={ref} className="card stack" aria-label={run.model_label}>
      <div className="spread">
        <div><h2 className="kit-card-title">{run.model_label}</h2>
          <p className="small muted">{run.model_label !== run.provider_name && <>{run.provider_name} · </>}{run.created_at && <When at={run.created_at} />}{exam.current_model === run.model_label && " · the model you use now"}</p></div>
        <RunStatusTag run={run} />
      </div>
      {error}
      {isLive(run) && (
        <div>
          <p className="small">{answered} of {plural(total, "question")} answered</p>
          <div className="ait-bar" role="progressbar" aria-label={`Progress of ${run.model_label}`} aria-valuemin={0} aria-valuemax={total} aria-valuenow={answered}><div style={{ width: `${total ? (answered / total) * 100 : 0}%` }} /></div>
        </div>
      )}
      {run.score !== null && (
        <div><p><strong>{scoreText(run)}</strong> <span className="small muted">on {plural(total, "question")}</span></p>
          {lo !== null && hi !== null && <RangeMark lo={lo} hi={hi} at={run.score} min={0} max={1} />}</div>
      )}
      {run.note && <p className={run.status === "failed" ? "alert alert-warning" : "small muted"}>{sentence(run.note)}</p>}
      {run.canary_leak && <p className="small muted">This model repeated the hidden marker that Agora adds to each question. Check its answers: it may be copying the question instead of answering.</p>}
      {run.self_reported && <p className="small muted">{run.confirmed ? "From your own server, confirmed by a second member." : "From your own server. Agora cannot check these marks, so other features count them only after a second member confirms them."}</p>}
      <div className="row">
        {answered > 0 && <button type="button" className={`btn btn-sm${run.status === "needs_grading" && !open ? " btn-primary" : ""}`} aria-expanded={open} onClick={onToggle}>{open ? "Hide answers" : run.status === "needs_grading" ? "Mark answers" : "See answers"}</button>}
        {isLive(run) && <ConfirmButton label="Stop" question="Stop this run? Answers so far are kept." yesLabel="Stop" disabled={busy} onConfirm={() => go(() => houseExam.cancel(exam.id, run.id), "Stopped.")} />}
        {run.status === "failed" && !run.self_reported && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void go(() => houseExam.retry(exam.id, run.id), "Continuing where it stopped.")}>Continue</button>}
        {run.self_reported && !run.confirmed && !run.yours && run.status === "done" && <ConfirmButton danger={false} label="Confirm these results" question="Do you know that these results are genuine?" yesLabel="Yes, confirm" disabled={busy} onConfirm={() => go(() => houseExam.confirm(exam.id, run.id), "Confirmed.")} />}
        {run.status === "done" && exam.current_model !== run.model_label && <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={async () => { if (await act(() => houseExam.useNow(exam.id, run.id).then(() => true), "Saved as the model you use now.")) refresh(); }}>We use this one now</button>}
      </div>
      {open && <RunAnswers examId={exam.id} run={run} onRun={onRun} />}
    </li>
  );
}

export function Runs({ exam, runs, focus, onChange, go }: {
  exam: ExamDetail; runs: ApiState<ExamRun[]>; focus: string | null; onChange: () => void; go: (t: ExamTab) => void;
}) {
  const [sheet, setSheet] = useState(false);
  const [openRun, setOpenRun] = useState(focus);
  const live = (runs.data ?? []).some(isLive);
  const { reload, setData } = runs;
  // While a model answers, look again every few seconds; stop as soon as nothing runs.
  const was = useRef(live);
  useEffect(() => {
    if (was.current && !live) { onChange(); toast("The run is finished."); }
    was.current = live;
    if (!live) return;
    const t = setInterval(() => { if (!document.hidden) reload(); }, 4000);
    return () => clearInterval(t);
  }, [live, reload, onChange]);
  const usable = exam.models.some((m) => m.approved && m.available && m.kind !== "group_server");
  const why = !exam.questions.approved ? "Approve at least one question first." : !usable ? (exam.is_admin ? "Choose a model that may see the questions first." : "A group admin has to choose the models that may see the questions first.") : "";
  const update = (r: ExamRun) => { setData((all) => (all ?? []).map((x) => (x.id === r.id ? r : x))); onChange(); };
  return (
    <div className="stack">
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={Boolean(why)} onClick={() => setSheet(true)}>Run the exam</button>
        {why && <span className="small muted">{why}</span>}
        {why && exam.questions.approved > 0 && exam.is_admin && <button type="button" className="btn btn-sm" onClick={() => go("models")}>Choose models</button>}
      </div>
      <p className="sr-only" role="status">{live ? "A run is in progress" : ""}</p>
      <Async state={runs}>
        {(rows) => rows.length === 0 ? <EmptyState k="trial" text="No model has taken this exam yet." /> : (
          <ul className="ait-list" aria-label="Runs, newest first">
            {[...rows].reverse().map((r) => <RunCard key={r.id} exam={exam} run={r} open={openRun === r.id} onToggle={() => setOpenRun(openRun === r.id ? null : r.id)} onRun={update} refresh={onChange} />)}
          </ul>
        )}
      </Async>
      <p className="small muted">When the group&rsquo;s AI allowance is used up, a run waits and goes on by itself later.</p>
      <BottomSheet open={sheet} onClose={() => setSheet(false)} title="Run the exam">
        <StartRun exam={exam} onClose={() => setSheet(false)} onStarted={() => { setSheet(false); reload(); onChange(); toast("Started. You get a notification when it is done."); }} />
      </BottomSheet>
    </div>
  );
}
