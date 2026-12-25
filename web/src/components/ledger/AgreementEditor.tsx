"use client";
import { useState } from "react";
import { ErrorLine, Field, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { ledger, type Agreement, type AgreementVersion, type Template } from "@/lib/api/ledger";

/** Writing a draft. Saving is refused when someone else changed the draft in the meantime. */
export function AgreementEditor({ a, v, t, onSaved, onCancel }: { a: Agreement; v: AgreementVersion; t: Template; onSaved: (a: Agreement) => void; onCancel: () => void }) {
  const [title, setTitle] = useState(a.title);
  const [sections, setSections] = useState(v.sections);
  const [order, setOrder] = useState(v.authorship_order);
  const [note, setNote] = useState(v.change_note);
  const [extra, setExtra] = useState("");
  const { busy, error, setError, run } = useAct();
  const own = Object.keys(sections).filter((k) => k.startsWith("x_") && sections[k] !== null).sort();
  const removed = own.filter((k) => sections[k] === "" && v.sections[k]);
  const left = Object.keys(a.people).filter((u) => !order.includes(u) && !a.membership_changes.left.includes(u));
  const move = (i: number, d: number) => setOrder((o) => { const n = [...o]; [n[i], n[i + d]] = [n[i + d]!, n[i]!]; return n; });
  const add = () => {
    const k = `x_${extra.trim()}`;
    if (!extra.trim()) return;
    if (k in sections) return setError("There is already a part with that name.");
    setSections({ ...sections, [k]: " " });
    setExtra("");
  };
  const area = (k: string, label: string) => {
    const id = `sec-${k}`;
    return (
      <Field key={k} id={id} label={label}>
        <textarea id={id} rows={4} maxLength={t.max_section_length} value={sections[k] === " " ? "" : sections[k]} onChange={(e) => setSections({ ...sections, [k]: e.target.value })} />
        {k.startsWith("x_") && <span><button type="button" className="btn btn-sm btn-ghost" onClick={() => setSections((now) => (v.sections[k] ? { ...now, [k]: "" } : Object.fromEntries(Object.entries(now).filter(([x]) => x !== k))))}>Remove this part</button></span>}
      </Field>
    );
  };
  const save = () => run(async () => onSaved(await ledger.edit(a.id, { title: title.trim() || a.title, sections, authorship_order: order, change_note: note, base_sha256: v.content_sha256 })), "Draft saved");
  return (
    <form className="card stack" aria-label="Edit the draft" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <Field id="ag-name" label="Name"><input id="ag-name" type="text" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      {t.order.map((k) => area(k, t.labels[k] ?? k))}
      {own.filter((k) => !removed.includes(k)).map((k) => area(k, k.slice(2)))}
      {own.length < t.max_extra_sections && (
        <Field id="ag-extra" label="Another part (optional)" hint="For example: money, travel, or what happens with a patent.">
          <div className={s.actions}><input id="ag-extra" type="text" maxLength={78} value={extra} aria-describedby="ag-extra-hint" onChange={(e) => setExtra(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} style={{ flex: "1 1 180px" }} />
            <button type="button" className="btn btn-sm" onClick={add}>Add</button></div>
        </Field>)}
      <fieldset className={s.group}>
        <legend className={s.legend}>Order of authors (optional)</legend>
        {order.length > 0 && <ol className={s.people}>{order.map((u, i) => (
          <li key={u} className={s.person}><span>{i + 1}. {a.people[u] ?? "Former member"}</span>
            <button type="button" className="btn btn-sm btn-ghost" disabled={i === 0} aria-label={`Move ${a.people[u]} up`} onClick={() => move(i, -1)}>Up</button>
            <button type="button" className="btn btn-sm btn-ghost" disabled={i === order.length - 1} aria-label={`Move ${a.people[u]} down`} onClick={() => move(i, 1)}>Down</button>
            <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove ${a.people[u]} from the order`} onClick={() => setOrder(order.filter((x) => x !== u))}>Remove</button></li>))}</ol>}
        {left.length > 0 && <div className={s.actions}>{left.map((u) => <button key={u} type="button" className="btn btn-sm" onClick={() => setOrder([...order, u])}>Add {a.people[u]}</button>)}</div>}
      </fieldset>
      {v.version > 1 && <Field id="ag-note" label="What changes, in one line"><input id="ag-note" type="text" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></Field>}
      <ErrorLine text={error} />
      <div className={s.actions}><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save draft"}</button><button type="button" className="btn btn-ghost" onClick={onCancel}>Stop editing</button></div>
    </form>
  );
}
