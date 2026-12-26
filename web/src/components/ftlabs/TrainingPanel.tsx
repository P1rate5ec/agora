"use client";
import { useState } from "react";
import { ftlabs, type Engagement, type LabOptions, type TrainingJob } from "@/lib/api/ftlabs";
import { download } from "@/lib/browserCrypto";
import { formatDay } from "@/lib/format";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle } from "@/components/kit";
import { JOB_STATUS, METHOD, size } from "./labels";
import { SettingsFields, readSpec, specText } from "./SettingsFields";
import { ActError, useAct, type Act } from "./useAct";
import s from "./ftlabs.module.css";

/** What the run did to the error on examples kept aside, in one sentence. */
export function resultLine(j: TrainingJob): string {
  const m = j.result.metrics ?? {};
  const before = Number(m.eval_loss_before), after = Number(m.eval_loss_after);
  if (!Number.isFinite(before) || !Number.isFinite(after) || before <= 0) return "";
  const change = Math.round((1 - after / before) * 100);
  const tail = ` (${before.toFixed(2)} before, ${after.toFixed(2)} after)`;
  return change > 0 ? `Its error on examples kept aside fell by ${change}%${tail}.` : `Its error on examples kept aside did not get lower${tail}.`;
}

export function Files({ e, j, act }: { e: Engagement; j: TrainingJob; act: Act }) {
  const files = j.result.files ?? [];
  if (!files.length || e.files_removed_at || !e.you_can.is_member) return null;
  return (
    <ul className={s.list} aria-label="Model files">
      {files.map((f) => (
        <li key={f.name}>
          <div className={s.row}><span>{f.name} <span className="small muted">{size(f.size)}</span></span>
            <button type="button" className="btn btn-sm" disabled={act.busy} aria-label={`Download ${f.name}`} onClick={() => void act.run(async () => download(await ftlabs.file(e.id, j.id, f.name), f.name))}>Download</button></div>
        </li>
      ))}
    </ul>
  );
}

function Run({ e, j, n, act }: { e: Engagement; j: TrainingJob; n: number; act: Act }) {
  const can = e.you_can;
  const live = j.status === "queued" || j.status === "running";
  const label = j.stopping ? "Stopping" : JOB_STATUS[j.status];
  return (
    <li>
      <div className={s.row}><strong>Run {n}</strong><span className="row">{j.practice && <span className="tag">Practice</span>}<span className="tag">{label}</span></span></div>
      <p className="small muted flush">{[j.spec.method && METHOD[j.spec.method], `started by ${j.submitted_by}`, j.created_at && formatDay(j.created_at), j.attempts > 1 && `attempt ${j.attempts}`].filter(Boolean).join(" · ")}</p>
      {j.status === "queued" && <p className="flush">{j.queue_position && j.queue_position > 1 ? `Number ${j.queue_position} in line for the training computer.` : "Next in line. It starts within a minute or so."}</p>}
      {j.status === "running" && (
        <>
          <div className={s.bar} role="progressbar" aria-label={`Run ${n}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(j.progress)}><span style={{ width: `${j.progress}%` }} /></div>
          <p className="small muted flush">{Math.round(j.progress)}% done</p>
        </>
      )}
      {j.failure && <p className={`notice ${s.text}`}>{j.failure}</p>}
      {j.status === "succeeded" && <p className="flush">{j.practice ? "This was a practice run: the numbers are made up and there is no real model." : resultLine(j)}</p>}
      {j.status === "removed" && <p className="small muted flush">Its files were removed.</p>}
      {live && can.stop_training && !j.stopping && <div><ConfirmButton label="Stop training" yesLabel="Stop" question="Stop this run? What it learned so far is lost."
        onConfirm={async () => { await act.run(() => ftlabs.stop(e.id, j.id), "Training is being stopped"); }} /></div>}
      {(j.status === "failed" || j.status === "cancelled") && can.train && <div><button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void act.run(() => ftlabs.retry(e.id, j.id), "Trying again")}>Try again</button></div>}
    </li>
  );
}

/** Training runs: start (the lab), watch, stop, try again. */
export function TrainingPanel({ e, options, reload }: { e: Engagement; options: LabOptions; reload: () => void }) {
  const act = useAct(reload);
  const [own, setOwn] = useState(false);
  const [spec, setSpec] = useState(specText(e.terms?.plan_spec));
  const can = e.you_can;
  if (!e.jobs.length && !can.train) return null;
  const ready = e.sources.some((d) => d.status === "active");
  const start = () => act.run(async () => {
    const v = own ? readSpec(spec) : null;
    if (typeof v === "string") throw new Error(v);
    await ftlabs.train(e.id, v);
    setOwn(false);
  }, "Training is in line");
  return (
    <section className="card stack" aria-label="Training">
      <CardTitle as="h2">Training</CardTitle>
      {e.jobs.length > 0 && <ul className={s.list} aria-label="Training runs">{e.jobs.map((j, i) => <Run key={j.id} e={e} j={j} n={i + 1} act={act} />).reverse()}</ul>}
      {can.train && (
        <div className="stack">
          {!ready && <p className="muted flush">Training can start once the group has registered data with permission.</p>}
          {own && <SettingsFields value={spec} onChange={setSpec} options={options} />}
          <div className="row">
            <button type="button" className={`btn btn-sm${e.jobs.length ? "" : " btn-primary"}`} disabled={act.busy || !ready} onClick={() => void start()}>{e.jobs.length ? "Start a new run" : "Start training"}</button>
            <button type="button" className="btn btn-sm btn-ghost" aria-expanded={own} onClick={() => setOwn(!own)}>{own ? "Use the plan's settings" : "Change the settings"}</button>
          </div>
        </div>
      )}
      <ActError act={act} />
    </section>
  );
}
