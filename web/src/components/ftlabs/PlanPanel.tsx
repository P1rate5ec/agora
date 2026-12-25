"use client";
import Link from "next/link";
import { useState } from "react";
import { ftlabs, type Engagement, type LabOptions } from "@/lib/api/ftlabs";
import { formatDay } from "@/lib/format";
import { money } from "@/components/escrow/DealCard";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle } from "@/components/kit";
import { METHOD, PLACE, hours, percent } from "./labels";
import { PlanForm } from "./PlanForm";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";

/** The lab's plan: read and agree (group admins), or write a new version (the lab). */
export function PlanPanel({ e, options, reload }: { e: Engagement; options: LabOptions; reload: () => void }) {
  const [editing, setEditing] = useState(false);
  const act = useAct(reload);
  const t = e.terms;
  const can = e.you_can;
  if (editing && can.plan) {
    return (
      <section className="card stack" aria-label="Plan">
        <CardTitle as="h2">{t ? "New plan" : "Propose a plan"}</CardTitle>
        {t?.agreed && <p className="notice" role="note">The group agreed to the current plan. It has to agree again to the new one.</p>}
        <PlanForm e={e} options={options} onDone={() => { setEditing(false); reload(); }} onCancel={() => setEditing(false)} />
      </section>
    );
  }
  const edit = can.plan && <button type="button" className={`btn btn-sm${t ? "" : " btn-primary"}`} onClick={() => setEditing(true)}>{t ? "Change the plan" : "Write a plan"}</button>;
  if (!t) return can.plan ? <section className="card stack" aria-label="Plan"><CardTitle as="h2">Plan</CardTitle><p className="muted flush">There is no plan yet.</p><div>{edit}</div></section> : null;
  const model = e.base_model_info;
  return (
    <section className="card stack" aria-label="Plan">
      <div className="spread"><CardTitle as="h2">Plan</CardTitle><span className="tag">{t.agreed ? "Agreed" : "Waiting for the group"}{t.version > 1 ? ` · version ${t.version}` : ""}</span></div>
      <p className="small muted flush">{t.proposed_by} proposed it{t.agreed && e.agreed_by ? `, ${e.agreed_by} agreed` : ""}.</p>
      {t.plan_note && <p className={s.text}>{t.plan_note}</p>}
      <dl className="kv">
        <div><dt>Starting model</dt><dd>{model?.label ?? t.base_model}{model && <><br /><span className="small muted">Licence: {model.licence_url ? <a href={model.licence_url} rel="noreferrer noopener" target="_blank">{model.licence}</a> : model.licence}</span></>}</dd></div>
        <div><dt>Trained</dt><dd>{PLACE[t.training_location]}</dd></div>
        {t.plan_spec.method && <div><dt>Training</dt><dd>{METHOD[t.plan_spec.method]}{e.plan_estimate ? `, ${hours(e.plan_estimate.wall_hours)} (a rough guess)` : ""}</dd></div>}
        <div><dt>Check</dt><dd>{t.acceptance.mode === "exam" ? `It must score ${percent(t.acceptance.threshold)} or more on your exam (${t.questions} questions, version ${t.acceptance.exam_version}).` : "Your group tries the model and decides. No exam."}</dd></div>
        <div><dt>Price</dt><dd>{t.price_minor ? money(t.price_minor, t.currency) : "Free"}{e.deal_id && <> · <Link href={`/escrow/${encodeURIComponent(e.deal_id)}`}>Payment deal</Link></>}</dd></div>
      </dl>
      {e.milestones.length > 0 && (
        <ul className={s.list} aria-label="Milestones">
          {e.milestones.map((m, i) => (
            <li key={i}>
              <div className={s.row}>
                <span>{m.title}{m.due && <span className="small muted"> · by {formatDay(`${m.due}T12:00:00`)}</span>}</span>
                {can.is_staff && t.agreed && !["handed_over", "declined", "cancelled", "failed"].includes(e.status)
                  ? <button type="button" className="btn btn-sm" disabled={act.busy} aria-pressed={!!m.done} aria-label={`${m.title}: done`} onClick={() => void act.run(() => ftlabs.milestone(e.id, i, !m.done))}>{m.done ? "Done" : "Mark done"}</button>
                  : <span className="tag">{m.done ? "Done" : "To do"}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <ActError act={act} />
      {(can.agree || edit) && (
        <div className="row">
          {can.agree && <ConfirmButton danger={false} className="btn-primary" label="Agree to this plan" yesLabel="Agree"
            question={t.price_minor ? `Agree for ${e.group_name}? This opens a payment deal of ${money(t.price_minor, t.currency)}.` : `Agree for ${e.group_name}?`}
            onConfirm={async () => { await act.run(() => ftlabs.agree(e.id, t.sha256), "Plan agreed"); }} />}
          {edit}
        </div>
      )}
      {e.status === "scoped" && can.is_group_admin && !can.agree && <p className="small muted flush">You proposed this paid plan yourself, so another group admin has to agree to it.</p>}
    </section>
  );
}
