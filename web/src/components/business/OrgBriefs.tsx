"use client";
import { Select } from "@/components/kit/Select";
import { useState } from "react";
import { Async, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { business, CATEGORY_LABEL, type BriefIn, type Category, type OrgBrief, type Role } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { ActionNote, useAction } from "./useAction";
import s from "./business.module.css";

const blank: BriefIn = { category: "beta_testing", title: "", body: "", compensation: "", fields: [], remote: true };

function BriefForm({ initial = blank, submitLabel, label, idPrefix, onSubmit, onCancel }: {
  initial?: BriefIn; submitLabel: string; label: string; idPrefix: string;
  onSubmit: (v: BriefIn) => Promise<unknown>; onCancel?: () => void;
}) {
  const [v, setV] = useState<BriefIn>(initial);
  const [fields, setFields] = useState((initial.fields ?? []).join(", "));
  const act = useAction();
  const set = <K extends keyof BriefIn>(k: K, x: BriefIn[K]) => setV((y) => ({ ...y, [k]: x }));
  return (
    <form className="stack" aria-label={label} onSubmit={(e) => {
      e.preventDefault();
      void act.run(async () => {
        await onSubmit({ ...v, fields: fields.split(",").map((f) => f.trim()).filter(Boolean).slice(0, 12) });
        if (!onCancel) { setV(blank); setFields(""); }
      });
    }}>
      <div className="field"><label htmlFor={`${idPrefix}-cat`}>Kind</label>
        <Select id={`${idPrefix}-cat`} value={v.category} onChange={(x) => set("category", x as Category)} options={(Object.keys(CATEGORY_LABEL) as Category[]).map((c) => ({ value: c, label: CATEGORY_LABEL[c] }))} /></div>
      <div className="field"><label htmlFor={`${idPrefix}-title`}>Title</label>
        <input id={`${idPrefix}-title`} type="text" required minLength={4} maxLength={160} value={v.title} onChange={(e) => set("title", e.target.value)} /></div>
      <div className="field"><label htmlFor={`${idPrefix}-body`}>What you need (at least 20 characters)</label>
        <textarea id={`${idPrefix}-body`} required minLength={20} maxLength={6000} rows={4} value={v.body} onChange={(e) => set("body", e.target.value)} /></div>
      <div className={s.filters}>
        <div className="field"><label htmlFor={`${idPrefix}-fields`}>Fields (comma separated)</label>
          <input id={`${idPrefix}-fields`} type="text" value={fields} onChange={(e) => setFields(e.target.value)} /></div>
        <div className="field"><label htmlFor={`${idPrefix}-comp`}>Compensation (optional)</label>
          <input id={`${idPrefix}-comp`} type="text" maxLength={200} value={v.compensation} onChange={(e) => set("compensation", e.target.value)} /></div>
      </div>
      <label className="check"><input type="checkbox" checked={v.remote} onChange={(e) => set("remote", e.target.checked)} /> Can be done remotely</label>
      <ActionNote error={act.error} note={act.note} />
      <div className="row">
        <button className="btn btn-primary btn-sm" type="submit" disabled={act.busy}>{submitLabel}</button>
        {onCancel && <button className="btn btn-ghost btn-sm" type="button" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

function Row({ b, role, onChange }: { b: OrgBrief; role: Role; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const act = useAction();
  const go = async (fn: () => Promise<unknown>) => { await act.run(async () => { await fn(); onChange(); }); };
  return (
    <li className={s.brief}>
      <div className="spread">
        <strong>{b.title}</strong>
        <StatusTag status={b.on_hold ? "on_hold" : b.status} />
      </div>
      <div className={s.meta}>{CATEGORY_LABEL[b.category]} · {b.pending_hands} raised hand{b.pending_hands === 1 ? "" : "s"} waiting</div>
      {b.on_hold && <p className="small muted">Members cannot see this: your plan covers fewer open briefs. Close another or change plan.</p>}
      {editing ? (
        <BriefForm idPrefix={b.id} label={`Edit ${b.title}`} submitLabel="Save changes" initial={b}
          onCancel={() => setEditing(false)} onSubmit={async (v) => { await business.editBrief(b.id, v); setEditing(false); onChange(); }} />
      ) : (
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Edit</button>
          {b.status === "open"
            ? <ConfirmButton label="Close" danger={false} yesLabel="Close brief" question="Stop showing this brief to members?" onConfirm={() => go(() => business.closeBrief(b.id))} />
            : <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => go(() => business.reopenBrief(b.id))}>Reopen</button>}
          {role !== "member" && <ConfirmButton label="Delete" yesLabel="Delete" question="Delete this brief and the hands raised on it?" onConfirm={() => go(() => business.deleteBrief(b.id))} />}
        </div>
      )}
      <ActionNote error={act.error} note={act.note} />
    </li>
  );
}

export function OrgBriefs({ slug, role, onChange }: { slug: string; role: Role; onChange: () => void }) {
  const st = useApi(() => business.orgBriefs(slug), [slug]);
  const changed = () => { st.reload(); onChange(); };
  return (
    <div className="stack">
      <Async state={st} empty={(d) => d.length === 0} emptyState={<p className="muted small">No briefs yet.</p>}>
        {(rows) => <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Your briefs">{rows.map((b) => <Row key={b.id} b={b} role={role} onChange={changed} />)}</ul>}
      </Async>
      <details>
        <summary>Post a new brief</summary>
        <div style={{ marginTop: "var(--space-3)" }}><BriefForm idPrefix="brief" label="Post a brief" submitLabel="Post brief" onSubmit={async (v) => { await business.createBrief(slug, v); changed(); }} /></div>
      </details>
    </div>
  );
}
