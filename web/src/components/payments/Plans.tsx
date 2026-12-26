"use client";
import Link from "next/link";
import { useState } from "react";
import { isProposed, payments, type PayConfig, type Plan, type Proposed } from "@/lib/api/payments";
import { moneyText } from "@/lib/money";
import { useApi } from "@/lib/useApi";
import { Async, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { ReportContent } from "@/components/ReportContent";
import { EmptyState, toast } from "@/components/kit";
import { dayText, Problem, useAction, type People } from "./bits";
import { PlanForm } from "./PlanForm";
import s from "./payments.module.css";

const STATUS = { active: "Running", paused: "Paused", cancelled: "Cancelled" } as const;
const MODE = { equal: "shared equally", single: "one person pays", custom: "shared by agreed parts" } as const;

export function Plans({ groupId, people, admin, archived, needsVote, config, currency, onChange }: {
  groupId: string; people: People; admin: boolean; archived: boolean; needsVote: boolean; config: PayConfig; currency: string; onChange: () => void;
}) {
  const list = useApi(() => payments.plans(groupId), [groupId]);
  const [form, setForm] = useState<Plan | "new" | null>(null);
  const [vote, setVote] = useState(false);
  const can = admin && !archived;
  const done = (said: string) => (r: Plan | Proposed | { status: string }) => {
    setForm(null);
    if (isProposed(r)) setVote(true); else toast(said);
    list.reload();
    onChange();
  };
  return (
    <section className="stack" aria-label="Split plans">
      {vote && <p className="alert" role="status" style={{ margin: 0 }}>Put to a vote. Nothing changes until the group agrees. <Link href="/governance">Open governance</Link></p>}
      {can && form === null && <div><button type="button" className="btn btn-primary btn-sm" onClick={() => setForm("new")}>New split plan</button></div>}
      {form !== null && people.ready && <PlanForm key={form === "new" ? "new" : form.plan_id} groupId={groupId} people={people} config={config} plan={form === "new" ? undefined : form} needsVote={needsVote} currency={currency}
        onCancel={() => setForm(null)} onDone={done(form === "new" ? "The plan is running." : "Saved. It counts from the next month.")} />}
      <Async state={list} skeletonCount={1} empty={(d) => d.length === 0 && form === null}
        emptyState={<EmptyState compact glyph="group" title="No split plan yet" text={can ? "Share a monthly cost: equally, by agreed parts, or with one payer." : "A group admin can share a monthly cost between members here."} />}>
        {(rows) => <>{rows.map((p) => <PlanCard key={p.plan_id} p={p} people={people} admin={can} canStop={admin} needsVote={needsVote} onEdit={() => setForm(p)} onDone={done} />)}</>}
      </Async>
    </section>
  );
}

function PlanCard({ p, people, admin, canStop, needsVote, onEdit, onDone }: {
  p: Plan; people: People; admin: boolean; canStop: boolean; needsVote: boolean; onEdit: () => void; onDone: (said: string) => (r: Plan | Proposed | { status: string }) => void;
}) {
  const { busy, err, run } = useAction();
  const live = p.status !== "cancelled";
  const ask = needsVote ? "The group votes on it first." : "";
  return (
    <article className={`card stack ${s.card}`} aria-label={p.name}>
      <div className={s.head}>
        <div className={s.what}><h2 style={{ margin: 0 }}>{p.name}</h2><p className={s.meta} style={{ margin: 0 }}>{moneyText(p.monthly_amount_minor, p.currency)} a month, {MODE[p.mode]}</p></div>
        <StatusTag status={p.status === "active" ? "" : p.status} label={STATUS[p.status]} />
      </div>
      {live && p.uncovered_minor > 0 && (
        <p className={`alert alert-warning ${s.warn}`} role="note" style={{ margin: 0 }}>{moneyText(p.uncovered_minor, p.currency)} a month is not covered: {p.left_member_ids.length === 1 ? "someone" : `${p.left_member_ids.length} people`} with a part left the group. Nobody else pays more because of it.{canStop ? " Change the plan to share it out again." : ""}</p>
      )}
      {live && Object.keys(p.amounts).length > 0 && (
        <ul className={s.rows} aria-label="Each month">
          {Object.entries(p.amounts).map(([u, a]) => <li key={u} className={s.row}><span className={s.what}>{people.name(u)}</span><span className={s.num}>{moneyText(a, p.currency)}</span></li>)}
        </ul>
      )}
      {live && <p className="small muted" style={{ margin: 0 }}>{p.next_charge_date ? `Shares are next asked for on ${dayText(p.next_charge_date)}.` : "Paused: no new shares are asked for."}</p>}
      {canStop && live && (
        <div className={s.acts}>
          {admin && <button type="button" className="btn btn-sm" aria-label={`Change ${p.name}`} disabled={busy} onClick={onEdit}>Change</button>}
          {p.status === "active"
            ? <ConfirmButton label="Pause" danger={false} disabled={busy} yesLabel="Pause it" question={`Stop asking for new shares until you resume? Shares already open stay open. ${ask}`} onConfirm={() => run(async () => onDone("Paused.")(await payments.changePlan(p.plan_id, { active: false })))} />
            : admin && <button type="button" className="btn btn-sm" aria-label={`Resume ${p.name}`} disabled={busy} onClick={() => run(async () => onDone("Running again.")(await payments.changePlan(p.plan_id, { active: true })))}>Resume</button>}
          <ConfirmButton label="Cancel plan" disabled={busy} yesLabel="Cancel it for good" question={`End this plan for good? Unpaid shares are no longer asked for. Money already paid stays in the group's wallet. ${ask}`} onConfirm={() => run(async () => onDone("The plan has ended.")(await payments.cancelPlan(p.plan_id)))} />
        </div>
      )}
      <Problem text={err} />
      <div><ReportContent surface="payments:plan" id={p.plan_id} what="the name of this plan" mine={p.created_by === people.me} /></div>
    </article>
  );
}
