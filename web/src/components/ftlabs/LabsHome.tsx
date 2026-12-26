"use client";
import Link from "next/link";
import { useState } from "react";
import { ftlabs, type EngagementRow, type Lab, type MySource } from "@/lib/api/ftlabs";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, EmptyState, PageHeader, StatusTag, timeAgo } from "@/components/ui";
import { CardTitle, Dialog, TabPanel, Tabs, YourTurn } from "@/components/kit";
import { useStaffRole } from "@/components/staff/staffKit";
import { RequestForm } from "./RequestForm";
import { SOURCE_STATUS, STATUS } from "./labels";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";
import { ReportContent } from "@/components/ReportContent";

function Projects({ rows, side, label }: { rows: EngagementRow[]; side: "group" | "lab"; label: string }) {
  return (
    <ul className={`card ${s.list}`} aria-label={label}>
      {rows.map((e) => (
        <li key={e.id}>
          <div className={s.row}>
            <Link href={`/fine-tuning-labs/${encodeURIComponent(e.id)}`}><strong>{e.goal.split("\n")[0]}</strong></Link>
            {(side === "group" ? ["scoped", "trained"] : ["requested"]).includes(e.status) ? <YourTurn>{STATUS[e.status]}</YourTurn> : <StatusTag status={e.status} label={STATUS[e.status]} />}
          </div>
          <p className="small muted flush">{side === "group" ? `${e.lab_name} · for ${e.group_name}` : `${e.group_name} · ${e.lab_name}`} · {timeAgo(e.updated_at)}</p>
        </li>
      ))}
    </ul>
  );
}

function LabCard({ lab, onAsk }: { lab: Lab; onAsk: () => void }) {
  const places = lab.free_places === 0 ? "Full for now. You can still ask; the lab starts when a place is free." : `${lab.free_places} of ${lab.capacity} places free`;
  return (
    <li className="card stack">
      <div className="spread"><CardTitle as="h2">{lab.name}</CardTitle><span className="tag">{lab.field}</span></div>
      {lab.description && <p className={s.text}>{lab.description}</p>}
      <p className="small muted flush">{lab.staff.length ? lab.staff.map((p) => `${p.name} (${p.title.toLowerCase()})`).join(", ") : "The team is being put together."}</p>
      <p className="small muted flush">{places}</p>
      <div><button type="button" className="btn btn-sm btn-primary" onClick={onAsk} aria-label={`Ask ${lab.name}`}>Ask this lab</button></div>
      <ReportContent surface="ftlabs:lab" id={lab.id} what="this lab" mine={lab.is_team} />
    </li>
  );
}

function MyData({ rows, reload }: { rows: MySource[]; reload: () => void }) {
  const act = useAct(reload);
  return (
    <div className="stack">
      <p className="muted">Data you registered or vouched for. You can withdraw your permission at any time, also after you leave the group.</p>
      <ActError act={act} />
      <ul className={`card ${s.list}`} aria-label="My data">
        {rows.map((d) => (
          <li key={d.id}>
            <div className={s.row}><strong>{d.name}</strong><span className="tag">{SOURCE_STATUS[d.status]}</span></div>
            <p className="small muted flush">{d.group_name}</p>
            {d.status !== "withdrawn" && (
              <div><ConfirmButton label="Withdraw permission" yesLabel="Withdraw"
                question={d.engagement_status === "handed_over" ? "The group already has the finished model. It will be told to stop using it." : "Training on it stops, and the file and models made from it are removed."}
                onConfirm={async () => { await act.run(() => ftlabs.withdraw(d.id), "Permission withdrawn"); }} /></div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Labs, my group's projects, the projects of labs I work for, and the data I gave permission for. */
export function LabsHome() {
  const options = useApi(() => ftlabs.options(), []);
  const labs = useApi(() => ftlabs.labs(), []);
  const mine = useApi(() => ftlabs.mine(), []);
  const data = useApi(() => ftlabs.mySources(), []);
  const { admin } = useStaffRole();
  const [tab, setTab] = useState("labs");
  const [asking, setAsking] = useState<Lab | null>(null);
  const forGroup = (mine.data ?? []).filter((e) => e.as_group);
  const forLab = (mine.data ?? []).filter((e) => e.as_staff && !e.as_group);
  const isTeam = (labs.data ?? []).some((l) => l.is_team) || forLab.length > 0;
  const waiting = (mine.data ?? []).filter((e) => e.as_staff && e.status === "requested").length;
  return (
    <>
      <PageHeader title="Fine-tuning labs" subtitle="Experts adapt a language model to your group's own work, with your data and your permission." actions={<div className="row"><PreviewTag />{admin && <Link className="btn btn-sm" href="/feature-queues?tab=ftlabs">Manage labs</Link>}</div>} />
      {options.data?.practice && <p className="notice" role="note">Practice mode: you can go through every step, but the training is only acted out and no real model comes out.</p>}
      <Tabs base="ftl" label="Fine-tuning labs" value={tab} onChange={setTab} items={[
        { id: "labs", label: "Labs" }, { id: "projects", label: "Our projects" }, ...(isTeam ? [{ id: "team", label: "Lab work", count: waiting }] : []), { id: "data", label: "My data" }]} />
      <TabPanel base="ftl" id={tab} className="stack">
        {tab === "labs" && (
          <Async state={labs} empty={(d) => d.length === 0} emptyState={<EmptyState k="study" title="No lab yet" text="Labs will show here once their experts are ready." actions={admin ? [{ label: "Open a lab", href: "/feature-queues?tab=ftlabs" }] : []} />}>
            {(d) => <ul className={`${s.plain} stack`} aria-label="Labs">{d.map((l) => <LabCard key={l.id} lab={l} onAsk={() => setAsking(l)} />)}</ul>}
          </Async>
        )}
        {tab === "projects" && (
          <Async state={mine} empty={() => forGroup.length === 0} emptyState={<EmptyState k="study" title="No project yet" text="Ask a lab, and the project shows here." actions={[{ label: "See the labs", onClick: () => setTab("labs") }]} />}>
            {() => <Projects rows={forGroup} side="group" label="Our projects" />}
          </Async>
        )}
        {tab === "team" && (
          <Async state={mine} empty={() => forLab.length === 0} emptyState={<EmptyState k="tasks" title="Nothing to do" text="Requests to your lab show here." />}>
            {() => <Projects rows={forLab} side="lab" label="Lab work" />}
          </Async>
        )}
        {tab === "data" && (
          <Async state={data} empty={(d) => d.length === 0} emptyState={<EmptyState k="consent" title="No data from you" text="Data you register for a project shows here, so you can withdraw your permission." />}>
            {(d) => <MyData rows={d} reload={data.reload} />}
          </Async>
        )}
      </TabPanel>
      <Dialog open={!!asking} onClose={() => setAsking(null)} title={asking ? `Ask ${asking.name}` : ""}>
        {asking && options.data && <RequestForm lab={asking} options={options.data} onCancel={() => setAsking(null)} />}
        {asking && !options.data && <p role={options.error ? "alert" : "status"}>{options.error ?? "Loading…"}</p>}
      </Dialog>
    </>
  );
}
