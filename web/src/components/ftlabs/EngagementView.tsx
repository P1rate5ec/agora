"use client";
import { useEffect } from "react";
import { ftlabs, type Engagement, type JobProgress } from "@/lib/api/ftlabs";
import { useApi, type ApiState } from "@/lib/useApi";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, PageHeader, StatusTag, timeAgo } from "@/components/ui";
import { CardTitle } from "@/components/kit";
import { ApiProblem } from "@/components/NotEnabled";
import { ENDED, STATUS, STEPS, historyText, nextStep, stepOf } from "./labels";
import { HandoverPanel } from "./HandoverPanel";
import { NotesPanel } from "./NotesPanel";
import { PlanPanel } from "./PlanPanel";
import { ResultsPanel } from "./ResultsPanel";
import { SourcesPanel } from "./SourcesPanel";
import { TrainingPanel } from "./TrainingPanel";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";
import { ReportContent } from "@/components/ReportContent";

export const POLL_MS = 5000;

/** While a run waits or trains, ask only for its progress; load the whole project again once something ended. */
function useProgress(id: string, state: ApiState<Engagement>, pollMs: number): void {
  const live = !!state.data?.jobs.some((j) => j.status === "queued" || j.status === "running");
  const { setData, reload, fetching } = state;
  useEffect(() => {
    if (!live || fetching) return; // a load under way is not cut off by the next look
    let on = true;
    const timer = setInterval(() => {
      if (document.visibilityState === "hidden") return;
      ftlabs.progress(id).then((p) => {
        if (!on) return;
        const by = new Map<string, JobProgress>(p.jobs.map((j) => [j.id, j]));
        if (!p.jobs.some((j) => j.status === "queued" || j.status === "running")) {
          on = false; // a slow answer still on its way must not load it a second time
          clearInterval(timer);
          reload();
        }
        else setData((cur) => (cur ? { ...cur, status: p.status, jobs: cur.jobs.map((j) => ({ ...j, ...by.get(j.id) })) } : cur!));
      }).catch(() => { /* a missed look is fine; the next one comes */ });
    }, pollMs);
    return () => { on = false; clearInterval(timer); };
  }, [id, live, fetching, pollMs, reload, setData]);
}

function Steps({ e }: { e: Engagement }) {
  const now = stepOf(e);
  const ended = ENDED.includes(e.status);
  return (
    <ol className={s.steps} aria-label="Steps">
      {STEPS.map((label, i) => {
        const state = i < now ? "done" : i === now && !ended ? "now" : "todo";
        return <li key={label} data-state={state} aria-current={state === "now" ? "step" : undefined}>{label}<span className="sr-only">{state === "done" ? ", done" : ""}</span></li>;
      })}
    </ol>
  );
}

function EndProject({ e, reload }: { e: Engagement; reload: () => void }) {
  const act = useAct(reload);
  if (!e.you_can.end) return null;
  const staffOnly = e.you_can.is_staff && !e.you_can.is_group_admin;
  const early = (e.status === "requested" || e.status === "scoped") && !e.jobs.length; // a later version of the plan is not a new request
  return (
    <div className="stack">
      <div>{staffOnly
        ? <AskButton danger label={early ? "Decline this request" : "End this project"} prompt="Tell the group why" submitLabel={early ? "Decline" : "End"} required
            onSubmit={async (note) => { await act.run(() => ftlabs.end(e.id, note), early ? "Request declined" : "Project ended"); }} />
        : <ConfirmButton label={early ? "Take the request back" : "End this project"} yesLabel={early ? "Take it back" : "End it"} question="Training stops, and the data files and models are removed from Agora's computers."
            onConfirm={async () => { await act.run(() => ftlabs.end(e.id, ""), early ? "Request taken back" : "Project ended"); }} />}</div>
      <ActError act={act} />
    </div>
  );
}

function History({ e }: { e: Engagement }) {
  return (
    <section className="card stack" aria-label="History">
      <CardTitle as="h2">History</CardTitle>
      <ol className={s.history}>
        {[...e.history].reverse().map((h, i) => (
          <li key={i}><span className="small muted"><time dateTime={h.at}>{timeAgo(h.at)}</time></span><span>{historyText(h.kind)}{h.note ? `: ${h.note}` : ""}{h.by && <span className="small muted"> · {h.by}</span>}</span></li>
        ))}
      </ol>
    </section>
  );
}

/** One project with a lab, for the group and for the lab team: the same page, with the buttons each side may use. */
export function EngagementView({ id, pollMs = POLL_MS }: { id: string; pollMs?: number }) {
  const state = useApi(() => ftlabs.get(id), [id]);
  const options = useApi(() => ftlabs.options(), []);
  useProgress(id, state, pollMs);
  const e = state.data;
  const reload = state.reload;
  const o = options.data;
  return (
    <>
      <PageHeader title={e ? e.lab_name : "Fine-tuning project"} subtitle={e ? `For ${e.group_name}` : undefined} showTitleOnPhone showSubtitleOnPhone back={{ href: "/fine-tuning-labs", label: "Fine-tuning labs" }}
        actions={<div className="row"><PreviewTag />{e && <StatusTag status={e.status} label={STATUS[e.status]} />}</div>} />
      {state.error && !e ? <ApiProblem error={state.error} what="This project" /> : (
        <Async state={state}>
          {(d) => (
            <div className="stack">
              {o?.practice && <p className="notice" role="note">Practice mode: the training is only acted out and no real model comes out.</p>}
              <section className="card stack" aria-label="Where it stands">
                <Steps e={d} />
                <p className={s.next}>{nextStep(d)}</p>
                {d.end_reason && <p className={s.text}>&ldquo;{d.end_reason}&rdquo;</p>}
                <details className={s.more} open={d.status === "requested" || d.status === "scoped"}>
                  <summary>What {d.group_name} asked for</summary>
                  <p className={s.text}>{d.goal}</p>
                  <p className="small muted flush">{d.requested_by}{d.team.length ? ` · worked on by ${d.team.join(", ")}` : ""}</p>
                </details>
              </section>
              {options.error && <p role="alert" className="alert alert-error">{options.error}</p>}
              {o && <HandoverPanel e={d} options={o} reload={reload} />}
              {o && <ResultsPanel e={d} options={o} reload={reload} />}
              {o && <TrainingPanel key={`t${d.terms?.version ?? 0}`} e={d} options={o} reload={reload} />}
              {o && <PlanPanel e={d} options={o} reload={reload} />}
              {o && <SourcesPanel e={d} options={o} reload={reload} />}
              <NotesPanel e={d} reload={reload} />
              <History e={d} />
              <EndProject e={d} reload={reload} />
              <div><ReportContent parts={[{ surface: "ftlabs:engagement", id: d.id, what: "the request and the plan" }, ...d.sources.map((x) => ({ surface: "ftlabs:source", id: x.id, what: "a note about data", mine: x.mine })), ...d.cards.map((c) => ({ surface: "ftlabs:card", id: c.id, what: c.kind === "dataset" ? "the notes about the data" : "the notes about the model" }))]} /></div>
            </div>
          )}
        </Async>
      )}
    </>
  );
}
