"use client";
import { useId, useState } from "react";
import { ftlabs, type Estimate, type LabOptions, type Method, type TrainingSpec } from "@/lib/api/ftlabs";
import { Select } from "@/components/kit";
import { DEFAULT_SPEC, GPU, METHOD, METHOD_HINT, hours } from "./labels";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";

type NumKey = "params_b" | "train_tokens_m" | "epochs" | "gpus" | "max_hours" | "learning_rate" | "batch_size" | "max_seq_len" | "max_steps" | "lora_rank" | "lora_alpha";
/** The form keeps text, so a number can be half typed. */
export type SpecText = { method: Method; gpu: string; seed?: number } & Record<NumKey, string>;

export function specText(spec: Partial<TrainingSpec> = {}): SpecText {
  const v = { ...DEFAULT_SPEC, ...spec };
  const num = (k: NumKey) => String(v[k] ?? DEFAULT_SPEC[k] ?? "");
  return { method: v.method, gpu: v.gpu, seed: v.seed, params_b: num("params_b"), train_tokens_m: num("train_tokens_m"), epochs: num("epochs"), gpus: num("gpus"), max_hours: num("max_hours"),
    learning_rate: num("learning_rate"), batch_size: num("batch_size"), max_seq_len: num("max_seq_len"), max_steps: num("max_steps"), lora_rank: num("lora_rank"), lora_alpha: num("lora_alpha") };
}
const LABELS: Record<NumKey, string> = {
  params_b: "Model size (billion parameters)", train_tokens_m: "Amount of text (million tokens)", epochs: "Passes over the data", gpus: "Graphics cards", max_hours: "Time limit (hours)",
  learning_rate: "Learning rate", batch_size: "Batch size", max_seq_len: "Longest example (tokens)", max_steps: "Most training steps", lora_rank: "LoRA rank", lora_alpha: "LoRA alpha",
};
const WHOLE: NumKey[] = ["epochs", "gpus", "max_hours", "batch_size", "max_seq_len", "max_steps", "lora_rank", "lora_alpha"];

/** The numbers to send, or the first thing that is wrong. The server checks the limits again. */
export function readSpec(t: SpecText): TrainingSpec | string {
  const out: Record<string, unknown> = { method: t.method, gpu: t.gpu, ...(t.seed === undefined ? {} : { seed: t.seed }) };
  for (const k of Object.keys(LABELS) as NumKey[]) {
    if (t.method === "full" && (k === "lora_rank" || k === "lora_alpha")) continue;
    const n = Number(t[k].trim().replace(",", "."));
    if (!t[k].trim() || !Number.isFinite(n) || n <= 0 || (WHOLE.includes(k) && !Number.isInteger(n))) {
      return `${LABELS[k]}: enter a ${WHOLE.includes(k) ? "whole " : ""}number above 0.`;
    }
    out[k] = n;
  }
  return out as unknown as TrainingSpec;
}

/** Training settings: the few that matter in front, the rest folded away. */
export function SettingsFields({ value, onChange, options }: { value: SpecText; onChange: (v: SpecText) => void; options: LabOptions }) {
  const id = useId();
  const act = useAct();
  const [est, setEst] = useState<Estimate | null>(null);
  const set = (patch: Partial<SpecText>) => { setEst(null); onChange({ ...value, ...patch }); };
  const num = (k: NumKey) => (
    <div className="field" key={k}>
      <label htmlFor={`${id}-${k}`}>{LABELS[k]}</label>
      <input id={`${id}-${k}`} type="text" inputMode="decimal" autoComplete="off" value={value[k]} onChange={(e) => set({ [k]: e.target.value })} />
    </div>
  );
  return (
    <fieldset className="stack" style={{ border: 0, margin: 0, padding: 0 }}>
      <legend className="small muted">Training settings</legend>
      <div className={s.grid}>
        <div className="field">
          <label htmlFor={`${id}-m`}>Kind of training</label>
          <Select id={`${id}-m`} value={value.method} onChange={(v) => set({ method: v as Method })} options={options.methods.map((m) => ({ value: m, label: METHOD[m] }))} />
        </div>
        <div className="field">
          <label htmlFor={`${id}-g`}>Graphics card</label>
          <Select id={`${id}-g`} value={value.gpu} onChange={(v) => set({ gpu: v })} options={options.gpus.map((g) => ({ value: g, label: GPU[g] ?? g }))} />
        </div>
        {num("params_b")}{num("train_tokens_m")}{num("epochs")}{num("max_hours")}
      </div>
      <p className="hint small muted">{METHOD_HINT}</p>
      <details className={s.more}>
        <summary>More settings</summary>
        <div className={s.grid}>
          {(["gpus", "learning_rate", "batch_size", "max_seq_len", "max_steps", ...(value.method === "full" ? [] : ["lora_rank", "lora_alpha"])] as NumKey[]).map(num)}
        </div>
      </details>
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void act.run(async () => {
          const spec = readSpec(value);
          if (typeof spec === "string") throw new Error(spec);
          setEst(await ftlabs.estimate(spec));
        })}>Estimate the time</button>
        {est && <span role="status">{hours(est.wall_hours)[0]!.toUpperCase() + hours(est.wall_hours).slice(1)} of training. A rough guess.</span>}
      </div>
      <ActError act={act} />
    </fieldset>
  );
}
