"use client";
import { useState, type FormEvent } from "react";
import { Select } from "@/components/kit/Select";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { manyhands, type Rule, type Study, type StudyInput } from "./api";
import { draftsFrom, schemaFrom } from "./data";
import { SchemaBuilder } from "./SchemaBuilder";
import { endOfDay, message } from "./text";

export const RULES: { value: Rule; label: string }[] = [
  { value: "alphabetical_by_lab", label: "Labs by name, proposer last" },
  { value: "submission_order", label: "Labs in the order they return data, proposer last" },
  { value: "proposer_first_then_alphabetical", label: "Proposer first, then labs by name" },
  { value: "proposer_first_then_submission_order", label: "Proposer first, then labs in the order they return data" },
];
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/** Write or change a draft. Nothing is shown to anyone until it is frozen. */
export function StudyForm({ study, onSaved, onCancel }: { study?: Study; onSaved: (s: Study) => void; onCancel?: () => void }) {
  const mine = useApi(() => groups.mine(), []);
  const [fields, setFields] = useState(() => draftsFrom(study?.data_schema));
  const [maxRows, setMaxRows] = useState(study?.data_schema.max_rows?.toString() ?? "");
  const [rule, setRule] = useState<Rule>(study?.authorship_rule ?? "alphabetical_by_lab");
  const [groupId, setGroupId] = useState(study?.group_id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    const { schema, problem } = schemaFrom(fields, maxRows);
    if (!s("title")) return setError("Give the study a title.");
    if (problem) return setError(problem);
    const body: StudyInput = {
      title: s("title"), summary: s("summary"), protocol: s("protocol"), materials: lines(s("materials")),
      required_methods: lines(s("methods")), data_schema: schema, target_labs: Number(s("target_labs") || 20),
      min_labs: Number(s("min_labs") || 2), ethics_required: fd.get("ethics") === "on",
      deadline: s("deadline") ? endOfDay(s("deadline")) : null, authorship_rule: rule, authorship_terms: s("terms"),
      group_id: groupId || null,
    };
    setBusy(true);
    setError(null);
    try {
      onSaved(study ? await manyhands.edit(study.id, body) : await manyhands.create(body));
    } catch (x) { setError(message(x)); } finally { setBusy(false); }
  }

  return (
    <form className="stack" onSubmit={submit} aria-label={study ? "Edit draft" : "New study"} noValidate>
      <div className="field"><label htmlFor="mh-title">Title</label>
        <input id="mh-title" name="title" required maxLength={300} defaultValue={study?.title} /></div>
      <div className="field"><label htmlFor="mh-summary">Summary</label>
        <textarea id="mh-summary" name="summary" rows={3} maxLength={3000} defaultValue={study?.summary} /></div>
      <div className="field"><label htmlFor="mh-protocol">Exact protocol</label>
        <textarea id="mh-protocol" name="protocol" rows={8} maxLength={20000} defaultValue={study?.protocol} />
        <span className="hint">Every step, amount and setting. It cannot be changed after you freeze it.</span></div>
      <div className="field"><label htmlFor="mh-materials">Materials, one per line (optional)</label>
        <textarea id="mh-materials" name="materials" rows={3} defaultValue={study?.materials.join("\n")} /></div>
      <div className="field"><label htmlFor="mh-methods">Methods a lab needs, one per line (optional)</label>
        <textarea id="mh-methods" name="methods" rows={2} defaultValue={study?.required_methods.join("\n")} /></div>
      <SchemaBuilder fields={fields} onChange={setFields} maxRows={maxRows} onMaxRows={setMaxRows} />
      <h2 className="gh">Labs, deadline and authorship</h2>
      <div className="row">
        <div className="field"><label htmlFor="mh-target">Lab places</label>
          <input id="mh-target" name="target_labs" type="number" min={2} max={200} defaultValue={study?.target_labs ?? 20} /></div>
        <div className="field"><label htmlFor="mh-min">Fewest labs for a result</label>
          <input id="mh-min" name="min_labs" type="number" min={2} max={200} defaultValue={study?.min_labs ?? 2} /></div>
        <div className="field"><label htmlFor="mh-deadline">Data due (end of day, UTC)</label>
          <input id="mh-deadline" name="deadline" type="date" defaultValue={study?.deadline?.slice(0, 10)} /></div>
      </div>
      <div className="field"><label htmlFor="mh-rule">Author order</label>
        <Select id="mh-rule" value={rule} options={RULES} onChange={(v) => setRule(v as Rule)} /></div>
      <div className="field"><label htmlFor="mh-terms">Extra terms (optional)</label>
        <textarea id="mh-terms" name="terms" rows={3} maxLength={3000} defaultValue={study?.authorship_terms} />
        <span className="hint">For example who may reuse the data. Every lab signs these. Not legal advice.</span></div>
      <label className="check"><input type="checkbox" name="ethics" defaultChecked={study?.ethics_required} /> Every lab needs ethics approval (or a written exemption) before returning data</label>
      <div className="field"><label htmlFor="mh-group">Your group (optional)</label>
        <Select id="mh-group" value={groupId} onChange={setGroupId}
          options={[{ value: "", label: "No group" }, ...(mine.data ?? []).filter((g) => g.kind !== "discuss").map((g) => ({ value: g.id, label: g.name }))]} />
        <span className="hint">With a group, your credit is logged there and a draft paper is started when results are released.</span></div>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save draft"}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
