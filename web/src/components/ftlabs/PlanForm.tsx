"use client";
import { useId, useState, type FormEvent } from "react";
import { ftlabs, type Engagement, type LabOptions, type TrainingPlace } from "@/lib/api/ftlabs";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { Select } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { CURRENCIES, PLACE } from "./labels";
import { SettingsFields, readSpec, specText } from "./SettingsFields";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** The lab's side: propose a plan, or a new version of it. */
export function PlanForm({ e, options, onDone, onCancel }: { e: Engagement; options: LabOptions; onDone: () => void; onCancel: () => void }) {
  const id = useId();
  const act = useAct(onDone);
  const exams = useApi(() => (options.exam_available ? ftlabs.exams(e.id) : Promise.resolve([])), [e.id, options.exam_available]);
  const old = e.terms;
  const [model, setModel] = useState(e.base_model);
  const [place, setPlace] = useState<TrainingPlace>(options.locations.includes(e.training_location) ? e.training_location : options.locations[0] ?? "agora_managed");
  const [note, setNote] = useState(old?.plan_note ?? "");
  const [steps, setSteps] = useState(e.milestones.length ? e.milestones.map((m) => ({ title: m.title, due: m.due ?? "" })) : [{ title: "", due: "" }]);
  const [mode, setMode] = useState<"exam" | "manual">(old?.acceptance.mode === "manual" || !options.exam_available ? "manual" : "exam");
  const [exam, setExam] = useState(old?.acceptance.exam_id ?? "");
  const [pass, setPass] = useState(String(Math.round((old?.acceptance.threshold || 0.8) * 100)));
  const [price, setPrice] = useState(e.price_minor ? (e.price_minor / 100).toFixed(2) : "0");
  const [currency, setCurrency] = useState(e.currency || "USD");
  const [spec, setSpec] = useState(specText(old?.plan_spec));
  const [problem, setProblem] = useState<string | null>(null);

  function check() {
    const settings = readSpec(spec);
    const mark = Number(pass), amount = Number(price.replace(",", "."));
    if (!model.trim()) return "Choose the starting model.";
    if (typeof settings === "string") return settings;
    if (mode === "exam" && !exam) return "Choose the exam the model has to pass.";
    if (mode === "exam" && !(mark > 0 && mark <= 100)) return "The pass mark is a number from 1 to 100.";
    if (!(amount >= 0)) return "The price is a number, 0 or more.";
    return { settings, mark, amount };
  }
  async function send(ev: FormEvent) {
    ev.preventDefault();
    const v = check();
    setProblem(typeof v === "string" ? v : null);
    if (typeof v === "string") return;
    await act.run(() => ftlabs.propose(e.id, {
      milestones: steps.filter((m) => m.title.trim()).map((m) => ({ title: m.title.trim(), due: m.due || null })),
      acceptance_mode: mode, acceptance_exam_id: mode === "exam" ? exam : "", acceptance_threshold: mode === "exam" ? v.mark / 100 : 0,
      price_minor: options.payments_available ? Math.round(v.amount * 100) : 0, currency, base_model: model.trim(), training_location: place, plan_note: note, plan_spec: v.settings,
    }), "Plan sent to the group");
  }
  const examRows = exams.data ?? [];
  return (
    <form className="stack" onSubmit={send} noValidate aria-label="Plan for the group">
      <div className={s.grid}>
        <div className="field">
          <label htmlFor={`${id}-model`}>Starting model</label>
          {options.base_models.length ? (
            <Select id={`${id}-model`} value={model} onChange={(v) => {
              setModel(v);
              const m = options.base_models.find((x) => x.key === v);
              if (m?.params_b) setSpec((cur) => ({ ...cur, params_b: String(m.params_b) }));
            }} options={[{ value: "", label: "Choose a model" }, ...options.base_models.map((m) => ({ value: m.key, label: `${m.label} (licence: ${m.licence})` }))]} />
          ) : <input id={`${id}-model`} type="text" maxLength={200} value={model} onChange={(x) => setModel(x.target.value)} placeholder="Name of an open model" />}
          {!options.practice && !options.base_models.length && <p className="hint">No starting model is installed on the training computer yet.</p>}
        </div>
        <div className="field">
          <label htmlFor={`${id}-place`}>Where it is trained</label>
          <Select id={`${id}-place`} value={place} onChange={(v) => setPlace(v as TrainingPlace)} options={options.locations.map((l) => ({ value: l, label: PLACE[l] }))} />
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${id}-note`}>What you will do, in plain words</label>
        <textarea id={`${id}-note`} rows={3} maxLength={2000} value={note} onChange={(x) => setNote(x.target.value)} />
      </div>
      <fieldset className={`stack ${s.part}`}>
        <legend>Milestones</legend>
        {steps.map((m, i) => (
          <div key={i} className={s.milestone}>
            <div className="field"><label htmlFor={`${id}-m${i}`}>Milestone {i + 1}</label>
              <input id={`${id}-m${i}`} type="text" maxLength={200} value={m.title} onChange={(x) => setSteps(steps.map((y, j) => (j === i ? { ...y, title: x.target.value } : y)))} /></div>
            <div className="field"><label htmlFor={`${id}-d${i}`}>Due</label>
              <input id={`${id}-d${i}`} type="date" value={m.due} onChange={(x) => setSteps(steps.map((y, j) => (j === i ? { ...y, due: x.target.value } : y)))} /></div>
            <button type="button" className="btn btn-ghost" aria-label={`Remove milestone ${i + 1}`} onClick={() => setSteps(steps.filter((_, j) => j !== i))}><Glyph k="erase" size="sm" /></button>
          </div>
        ))}
        {steps.length < 20 && <div><button type="button" className="btn btn-sm" onClick={() => setSteps([...steps, { title: "", due: "" }])}>Add a milestone</button></div>}
      </fieldset>
      <div className="field">
        <label htmlFor={`${id}-mode`}>How the group checks the model</label>
        <Select id={`${id}-mode`} value={mode} onChange={(v) => setMode(v as "exam" | "manual")} options={[
          ...(options.exam_available ? [{ value: "exam", label: "It passes one of the group's exams" }] : []), { value: "manual", label: "The group tries it and decides" }]} />
      </div>
      {mode === "exam" && (
        <div className={s.grid}>
          <div className="field">
            <label htmlFor={`${id}-exam`}>Exam</label>
            <Select id={`${id}-exam`} value={exam} onChange={setExam} options={[{ value: "", label: exams.loading ? "Loading…" : "Choose an exam" },
              ...examRows.map((x, i) => ({ value: x.id, label: `${x.title || `Exam ${i + 1}`}, version ${x.version}, ${plural(x.questions, "question")}${!x.title && x.last_run_at ? `, last run ${formatAbsolute(x.last_run_at)}` : ""}` }))]} />
            {exams.error && <p role="alert" className="hint">Could not load the exams: {exams.error}</p>}
            {!exams.loading && !exams.error && examRows.length === 0 && <p className="hint">This group has no exam that was run at least once. The group makes one in House Exam and tries it on any model first.</p>}
          </div>
          <div className="field"><label htmlFor={`${id}-pass`}>Pass mark (%)</label>
            <input id={`${id}-pass`} type="text" inputMode="decimal" value={pass} onChange={(x) => setPass(x.target.value)} /></div>
        </div>
      )}
      {options.payments_available && (
        <div className={s.grid}>
          <div className="field"><label htmlFor={`${id}-price`}>Price (0 for free)</label>
            <input id={`${id}-price`} type="text" inputMode="decimal" value={price} onChange={(x) => setPrice(x.target.value)} /></div>
          <div className="field"><label htmlFor={`${id}-cur`}>Currency</label>
            <Select id={`${id}-cur`} value={currency} onChange={setCurrency} options={[...new Set([currency, ...CURRENCIES])].map((c) => ({ value: c, label: c }))} /></div>
        </div>
      )}
      <SettingsFields value={spec} onChange={setSpec} options={options} />
      {problem && <p role="alert" className="alert alert-error">{problem}</p>}
      <ActError act={act} />
      <div className="row">
        <button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Sending…" : "Send the plan"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
