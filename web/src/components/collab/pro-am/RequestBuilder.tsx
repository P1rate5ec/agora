"use client";
import { useState, type FormEvent } from "react";
import { Select } from "@/components/kit/Select";
import { groups as groupsApi } from "@/lib/api/groups";
import { CREDITS, EQUIPMENT, FIELD_KINDS, KINDS, fieldOrder, proam, type DataField, type ProamRequestView, type RequestInput } from "@/lib/api/proam";
import { isEnabled } from "@/lib/release";
import { useApi } from "@/lib/useApi";
import { useFeatures } from "@/lib/useFeatures";
import { Field, Problem, endOfDay, useAction, words } from "./common";

/** The feature that gives each kind of credit: while it is off, that credit cannot be promised. */
const CREDIT_NEEDS: Record<string, string> = { co_authorship: "ledger", assists: "assists", paid: "escrow" };

interface Row { key: number; name: string; type: string; unit: string; min: string; max: string; values: string; optional: boolean }
let seq = 0;
const blank = (): Row => ({ key: ++seq, name: "", type: "number", unit: "", min: "", max: "", values: "", optional: false });
const toRows = (r: ProamRequestView): Row[] => fieldOrder(r.data_format).map((name) => {
  const f = r.data_format.fields[name]!;
  return { key: ++seq, name, type: f.type, unit: f.unit ?? "", min: f.min?.toString() ?? "", max: f.max?.toString() ?? "", values: (f.values ?? []).join(", "), optional: f.required === false };
});

export function formatOf(rows: Row[]): RequestInput["data_format"] {
  const fields: Record<string, DataField> = {};
  for (const row of rows) {
    const f: DataField = { type: row.type, required: !row.optional };
    if (row.type === "enum") f.values = words(row.values);
    if ((row.type === "number" || row.type === "integer") && row.min !== "") f.min = Number(row.min);
    if ((row.type === "number" || row.type === "integer") && row.max !== "") f.max = Number(row.max);
    if (row.unit.trim()) f.unit = row.unit.trim();
    fields[row.name.trim()] = f;
  }
  return { fields, order: rows.map((r) => r.name.trim()) };
}

function FieldRow({ row, i, onChange, onRemove }: { row: Row; i: number; onChange: (r: Row) => void; onRemove?: () => void }) {
  const id = `df-${row.key}`;
  const num = row.type === "number" || row.type === "integer";
  return (
    <fieldset className="card stack" aria-label={`Data field ${i + 1}`}>
      <div className="spread"><strong>Data field {i + 1}</strong>{onRemove && <button type="button" className="btn btn-sm btn-ghost" onClick={onRemove}>Remove</button>}</div>
      <div className="row">
        <Field id={`${id}-n`} label="Name"><input id={`${id}-n`} required maxLength={60} placeholder="magnitude" value={row.name} onChange={(e) => onChange({ ...row, name: e.target.value })} /></Field>
        <Field id={`${id}-t`} label="Kind of answer"><Select id={`${id}-t`} value={row.type} onChange={(type) => onChange({ ...row, type })} options={Object.entries(FIELD_KINDS).map(([value, label]) => ({ value, label }))} /></Field>
        <Field id={`${id}-u`} label="Unit (optional)"><input id={`${id}-u`} maxLength={20} value={row.unit} onChange={(e) => onChange({ ...row, unit: e.target.value })} /></Field>
      </div>
      {num && (
        <div className="row">
          <Field id={`${id}-min`} label="Smallest (optional)"><input id={`${id}-min`} type="number" step="any" value={row.min} onChange={(e) => onChange({ ...row, min: e.target.value })} /></Field>
          <Field id={`${id}-max`} label="Largest (optional)"><input id={`${id}-max`} type="number" step="any" value={row.max} onChange={(e) => onChange({ ...row, max: e.target.value })} /></Field>
        </div>
      )}
      {row.type === "enum" && <Field id={`${id}-v`} label="Choices (comma separated)"><input id={`${id}-v`} required value={row.values} onChange={(e) => onChange({ ...row, values: e.target.value })} /></Field>}
      <label className="check"><input type="checkbox" checked={row.optional} onChange={(e) => onChange({ ...row, optional: e.target.checked })} /> May be left empty</label>
    </fieldset>
  );
}

const DECLARE = [
  ["declared_hazards", "Involves a hazard (chemicals, heights, high voltage, flying, looking near the Sun…)"],
  ["declared_human_subjects", "Involves people as subjects (surveys, samples, recordings)"],
  ["declared_protected_species", "Involves protected species or their nests, dens or roosts"],
] as const;

/** Post a request, or edit one nobody has offered on yet. */
export function RequestBuilder({ editing, onSaved, onCancel }: { editing?: ProamRequestView; onSaved: (r: ProamRequestView) => void; onCancel: () => void }) {
  const [rows, setRows] = useState<Row[]>(() => (editing ? toRows(editing) : [blank()]));
  const [kind, setKind] = useState(editing?.kind ?? "observation");
  const [credit, setCredit] = useState(editing?.credit_type ?? "acknowledgement");
  const [group, setGroup] = useState(editing?.credit_group_id ?? "");
  const [currency, setCurrency] = useState(editing?.currency ?? "USD");
  const [equipment, setEquipment] = useState<string[]>(editing?.required_equipment ?? []);
  const features = useFeatures().data;
  const credits = Object.entries(CREDITS).filter(([value]) => value === editing?.credit_type || !CREDIT_NEEDS[value] || isEnabled(features, CREDIT_NEEDS[value]));
  const myGroups = useApi(() => groupsApi.mine(), []);
  const act = useAction();
  const day = editing?.deadline ? editing.deadline.slice(0, 10) : "";

  async function save(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    const body: RequestInput = {
      title: s("title"), kind, specs: s("specs"), data_format: formatOf(rows), deadline: s("deadline") ? endOfDay(s("deadline")) : null,
      region: s("region"), required_equipment: equipment, required_skills: words(s("skills")), credit_type: credit,
      credit_group_id: credit === "co_authorship" ? group : null,
      pay_amount_minor: credit === "paid" ? Math.round(Number(s("pay")) * 100) : null, currency,
      safety_notes: s("safety"), declared_hazards: fd.get("declared_hazards") === "on",
      declared_human_subjects: fd.get("declared_human_subjects") === "on",
      declared_protected_species: fd.get("declared_protected_species") === "on", max_takers: Number(s("takers") || 3),
    };
    let saved: ProamRequestView | undefined;
    if (await act.run(async () => { saved = editing ? await proam.edit(editing.id, body) : await proam.create(body); }) && saved) onSaved(saved);
  }

  return (
    <form className="stack" aria-label={editing ? "Edit request" : "Post a request"} onSubmit={save}>
      <Field id="rb-title" label="Title"><input id="rb-title" name="title" required minLength={3} maxLength={300} defaultValue={editing?.title} /></Field>
      <Field id="rb-kind" label="Kind of work"><Select id="rb-kind" value={kind} onChange={setKind} options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))} /></Field>
      <Field id="rb-specs" label="Exactly what to do" hint="Timing, settings, method. At least 10 characters.">
        <textarea id="rb-specs" name="specs" required minLength={10} maxLength={10000} rows={5} defaultValue={editing?.specs} />
      </Field>
      <h2 className="gh">What to send back</h2>
      {rows.map((row, i) => <FieldRow key={row.key} row={row} i={i} onChange={(next) => setRows(rows.map((x) => (x.key === row.key ? next : x)))}
        onRemove={rows.length > 1 ? () => setRows(rows.filter((x) => x.key !== row.key)) : undefined} />)}
      {rows.length < 30 && <div className="row"><button type="button" className="btn btn-sm" onClick={() => setRows([...rows, blank()])}>Add a data field</button></div>}
      <p className="small muted">Exact locations cannot be asked for. Add a field called “region” if you need to know roughly where.</p>
      <fieldset className="field">
        <legend>Equipment needed (any one of these; none ticked means anyone)</legend>
        <div className="row">
          {Object.entries(EQUIPMENT).map(([value, label]) => (
            <label key={value} className="check"><input type="checkbox" checked={equipment.includes(value)}
              onChange={(e) => setEquipment(e.target.checked ? [...equipment, value] : equipment.filter((x) => x !== value))} /> {label}</label>
          ))}
        </div>
      </fieldset>
      <Field id="rb-skills" label="Helpful skills (optional, comma separated)"><input id="rb-skills" name="skills" defaultValue={editing?.required_skills.join(", ")} /></Field>
      <Field id="rb-region" label="Region (optional)" hint="Country, province or city, e.g. CA-ON. Leave empty for anywhere."><input id="rb-region" name="region" maxLength={40} defaultValue={editing?.region} /></Field>
      <div className="row">
        <Field id="rb-deadline" label="Deadline (optional)"><input id="rb-deadline" name="deadline" type="date" min={new Date().toISOString().slice(0, 10)} defaultValue={day} /></Field>
        <Field id="rb-takers" label="How many people"><input id="rb-takers" name="takers" type="number" min={1} max={20} defaultValue={editing?.max_takers ?? 3} /></Field>
      </div>
      <Field id="rb-credit" label="What they get" hint="You are promising this to everyone whose work you accept.">
        <Select id="rb-credit" value={credit} onChange={setCredit} options={credits.map(([value, label]) => ({ value, label }))} />
      </Field>
      {credit === "co_authorship" && (
        <Field id="rb-group" label="Your group that records the credit" hint="A helper must join this group before the credit can be written to its ledger.">
          <Select id="rb-group" value={group} onChange={setGroup} required
            options={[{ value: "", label: myGroups.error ? "Could not load your groups" : "Choose a group…" }, ...(myGroups.data ?? []).map((g) => ({ value: g.id, label: g.name }))]} />
        </Field>
      )}
      {credit === "paid" && (
        <div className="row">
          <Field id="rb-pay" label="Amount per person" hint="Test money only. Nothing is charged or paid. Members aged 18 or older only.">
            <input id="rb-pay" name="pay" type="number" required min={0.01} max={10000} step={0.01} defaultValue={editing?.pay_amount_minor ? editing.pay_amount_minor / 100 : ""} />
          </Field>
          <Field id="rb-cur" label="Currency"><Select id="rb-cur" value={currency} onChange={setCurrency} options={["USD", "EUR", "GBP"].map((value) => ({ value, label: value }))} /></Field>
        </div>
      )}
      <Field id="rb-safety" label="Safety notes (optional)"><textarea id="rb-safety" name="safety" maxLength={3000} defaultValue={editing?.safety_notes} /></Field>
      <fieldset className="field">
        <legend>Tell us if any of these apply</legend>
        {DECLARE.map(([name, label]) => <label key={name} className="check"><input type="checkbox" name={name} defaultChecked={editing?.[name]} /> {label}</label>)}
        <span className="hint">Such requests are read by Agora staff before anyone sees them. The same happens if the wording suggests one of these. This check is not legal advice or an ethics approval.</span>
      </fieldset>
      <Problem error={act.error} />
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : editing ? "Save changes" : "Post request"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
