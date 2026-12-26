"use client";
import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import { ftlabs, type Lab, type LabOptions, type TrainingPlace } from "@/lib/api/ftlabs";
import { GroupPicker } from "@/components/FeatureScreen";
import { Select } from "@/components/kit";
import { PLACE } from "./labels";
import { ActError, useAct } from "./useAct";

const GOAL_MAX = 4000;

/** Ask a lab for a model, in the group's own words. The lab turns it into a plan. */
export function RequestForm({ lab, options, onCancel }: { lab: Lab; options: LabOptions; onCancel: () => void }) {
  const id = useId();
  const router = useRouter();
  const act = useAct();
  const [group, setGroup] = useState("");
  const [does, setDoes] = useState("");
  const [data, setData] = useState("");
  const [good, setGood] = useState("");
  const [model, setModel] = useState("");
  const [place, setPlace] = useState<TrainingPlace>(options.locations[0] ?? "agora_managed");
  const [missing, setMissing] = useState<string | null>(null);

  async function send(e: FormEvent) {
    e.preventDefault();
    const goal = [does.trim(), data.trim() && `Our data: ${data.trim()}`, good.trim() && `A good result: ${good.trim()}`].filter(Boolean).join("\n\n");
    const problem = !group ? "Choose the group this is for." : does.trim().length < 10 ? "Say in a sentence what the model should do." : goal.length > GOAL_MAX ? "This is too long. Shorten it a little." : null;
    setMissing(problem);
    if (problem) return;
    await act.run(async () => {
      const made = await ftlabs.request(lab.id, { group_id: group, goal, base_model: model, training_location: place });
      router.push(`/fine-tuning-labs/${encodeURIComponent(made.id)}`);
    }, `Sent to ${lab.name}`);
  }
  const area = (name: string, label: string, hint: string, value: string, set: (v: string) => void, required = false) => (
    <div className="field">
      <label htmlFor={`${id}-${name}`}>{label}{required ? "" : " (optional)"}</label>
      <textarea id={`${id}-${name}`} rows={3} maxLength={1800} value={value} onChange={(x) => set(x.target.value)} aria-describedby={`${id}-${name}-h`} />
      <p id={`${id}-${name}-h`} className="hint">{hint}</p>
    </div>
  );
  return (
    <form className="stack" onSubmit={send} noValidate aria-label={`Ask ${lab.name}`}>
      <GroupPicker value={group} onChange={setGroup} />
      {area("does", "What should the model do?", "For example: read our field notes and suggest a species name.", does, setDoes, true)}
      {area("data", "What data do you have?", "Describe it only. Do not paste the data here.", data, setData)}
      {area("good", "How will you know it is good?", "For example: right in 8 of 10 cases on questions we wrote.", good, setGood)}
      {options.base_models.length > 0 && (
        <div className="field">
          <label htmlFor={`${id}-model`}>Starting model</label>
          <Select id={`${id}-model`} value={model} onChange={setModel}
            options={[{ value: "", label: "Let the lab choose" }, ...options.base_models.map((m) => ({ value: m.key, label: m.label }))]} />
        </div>
      )}
      {options.locations.length > 1 && (
        <div className="field">
          <label htmlFor={`${id}-place`}>Where may it be trained?</label>
          <Select id={`${id}-place`} value={place} onChange={(v) => setPlace(v as TrainingPlace)} options={options.locations.map((l) => ({ value: l, label: PLACE[l] }))} />
        </div>
      )}
      <p className="small muted">Nothing is trained and nothing costs money until your group agrees to the lab&rsquo;s plan.</p>
      {missing && <p role="alert" className="alert alert-error">{missing}</p>}
      <ActError act={act} />
      <div className="row">
        <button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Sending…" : "Send request"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
