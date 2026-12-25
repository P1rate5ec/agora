"use client";
import { useId, useState, type FormEvent } from "react";
import type { ItemContent, ItemInput, ItemKind } from "@/lib/api/houseExam";
import { Select } from "@/components/kit";
import { KINDS, useAct } from "./parts";

/** Write a question, or change a draft before approving it. Also checks the number, so nobody learns it after sending. */
export function QuestionForm({ label, start, submit, onDone, onCancel }: {
  label: string; start?: ItemContent; submit: (q: ItemInput) => Promise<unknown>; onDone: () => void; onCancel?: () => void;
}) {
  const id = useId();
  const [kind, setKind] = useState<ItemKind>(start?.kind ?? "rubric");
  const [percent, setPercent] = useState(start?.relative ?? false);
  const { busy, act, error, setErr } = useAct();
  async function send(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = ev.currentTarget;
    const fd = new FormData(form);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    let tolerance = 0;
    if (kind === "numeric") {
      const reference = Number(s("reference").replace("\u2212", "-"));
      tolerance = Number(s("tolerance") || 0);
      if (!s("reference") || !Number.isFinite(reference)) return setErr("Write the right answer as a plain number, for example 0.31 or 4e5.");
      if (!Number.isFinite(tolerance) || tolerance < 0) return setErr("How far off an answer may be has to be a number, zero or more.");
      if (percent) tolerance /= 100;
    }
    const ok = await act(async () => { await submit({ question: s("question"), reference: s("reference"), kind, rubric: kind === "rubric" ? s("rubric") : "", tolerance, relative: kind === "numeric" && percent }); return true; });
    if (ok) { form.reset(); onDone(); }
  }
  return (
    <form className="stack" onSubmit={send} aria-label={label}>
      {error}
      <div className="field"><label htmlFor={`${id}-q`}>Question</label>
        <textarea id={`${id}-q`} name="question" rows={4} required maxLength={8000} defaultValue={start?.question} aria-describedby={`${id}-qh`} />
        <span id={`${id}-qh`} className="small muted">Include everything needed to answer it. The model sees only this text.</span></div>
      <div className="field"><label htmlFor={`${id}-k`}>Kind of answer</label>
        <Select id={`${id}-k`} value={kind} onChange={(v) => setKind(v as ItemKind)} options={KINDS} />
        <span className="small muted">{KINDS.find((k) => k.value === kind)!.hint}</span></div>
      <div className="field"><label htmlFor={`${id}-a`}>Right answer</label>
        {kind === "rubric" ? <textarea id={`${id}-a`} name="reference" rows={3} required maxLength={4000} defaultValue={start?.reference} />
          : <input id={`${id}-a`} name="reference" type="text" inputMode={kind === "numeric" ? "decimal" : undefined} required maxLength={400} defaultValue={start?.reference} />}
        <span className="small muted">The model never sees this.</span></div>
      {kind === "rubric" && (
        <div className="field"><label htmlFor={`${id}-r`}>What a good answer must contain (optional)</label>
          <textarea id={`${id}-r`} name="rubric" rows={2} maxLength={4000} defaultValue={start?.rubric} /></div>
      )}
      {kind === "numeric" && (
        <div className="row">
          <div className="field"><label htmlFor={`${id}-t`}>How far off still counts as right</label>
            <input id={`${id}-t`} name="tolerance" type="text" inputMode="decimal" defaultValue={start ? (start.relative ? Number((start.tolerance * 100).toPrecision(6)) : start.tolerance) : 0} /></div>
          <div className="field"><label htmlFor={`${id}-u`}>Measured in</label>
            <Select id={`${id}-u`} value={percent ? "percent" : "same"} onChange={(v) => setPercent(v === "percent")} options={[{ value: "same", label: "The same unit" }, { value: "percent", label: "Percent of the right answer" }]} /></div>
        </div>
      )}
      <div className="row"><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : label}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}</div>
    </form>
  );
}
