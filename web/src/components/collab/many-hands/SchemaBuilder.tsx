"use client";
import { Select } from "@/components/kit/Select";
import { blankField, MAX_FIELDS, MAX_ROWS, TYPE_LABELS, type FieldDraft } from "./data";
import type { FieldType } from "./api";

const TYPES = Object.entries(TYPE_LABELS).map(([value, label]) => ({ value, label }));

function FieldRow({ f, i, onChange, onRemove }: { f: FieldDraft; i: number; onChange: (f: FieldDraft) => void; onRemove?: () => void }) {
  const id = `mh-f${f.key}`;
  const set = (patch: Partial<FieldDraft>) => onChange({ ...f, ...patch });
  const numeric = f.type === "number" || f.type === "integer";
  return (
    <fieldset className="card stack" aria-label={`Field ${i + 1}`}>
      <div className="spread">
        <strong>Field {i + 1}</strong>
        {onRemove && <button type="button" className="btn btn-sm btn-ghost" onClick={onRemove} aria-label={`Remove field ${i + 1}`}>Remove</button>}
      </div>
      <div className="row">
        <div className="field" style={{ flex: "1 1 180px" }}>
          <label htmlFor={`${id}-name`}>Name</label>
          <input id={`${id}-name`} value={f.name} maxLength={64} placeholder="for example temp_c" onChange={(e) => set({ name: e.target.value })} />
        </div>
        <div className="field" style={{ flex: "1 1 180px" }}>
          <label htmlFor={`${id}-type`}>Type</label>
          <Select id={`${id}-type`} value={f.type} options={TYPES} onChange={(v) => set({ type: v as FieldType })} />
        </div>
      </div>
      <label className="check"><input type="checkbox" checked={f.required} onChange={(e) => set({ required: e.target.checked })} /> Every row must have it</label>
      {numeric && (
        <div className="row">
          <div className="field"><label htmlFor={`${id}-min`}>Lowest (optional)</label>
            <input id={`${id}-min`} inputMode="decimal" value={f.min} onChange={(e) => set({ min: e.target.value })} /></div>
          <div className="field"><label htmlFor={`${id}-max`}>Highest (optional)</label>
            <input id={`${id}-max`} inputMode="decimal" value={f.max} onChange={(e) => set({ max: e.target.value })} /></div>
        </div>
      )}
      {f.type === "string" && (
        <div className="field"><label htmlFor={`${id}-len`}>Longest answer in characters (optional)</label>
          <input id={`${id}-len`} type="number" min={1} max={2000} value={f.maxLength} onChange={(e) => set({ maxLength: e.target.value })} /></div>
      )}
      {f.type === "enum" && (
        <div className="field"><label htmlFor={`${id}-choices`}>Choices, one per line</label>
          <textarea id={`${id}-choices`} rows={3} value={f.choices} onChange={(e) => set({ choices: e.target.value })} /></div>
      )}
      <div className="field"><label htmlFor={`${id}-help`}>How to measure it (optional)</label>
        <input id={`${id}-help`} value={f.help} maxLength={300} onChange={(e) => set({ help: e.target.value })} /></div>
    </fieldset>
  );
}

/** The data each lab returns, built row by row. */
export function SchemaBuilder({ fields, onChange, maxRows, onMaxRows }: {
  fields: FieldDraft[]; onChange: (f: FieldDraft[]) => void; maxRows: string; onMaxRows: (v: string) => void;
}) {
  return (
    <section className="stack" aria-labelledby="mh-schema">
      <h2 id="mh-schema" className="gh">Data each lab returns</h2>
      <p className="hint">One field per column of the results table. Labs get a form made from these, and can paste CSV.</p>
      {fields.map((f, i) => (
        <FieldRow key={f.key} f={f} i={i} onChange={(next) => onChange(fields.map((x) => (x.key === f.key ? next : x)))}
          onRemove={fields.length > 1 ? () => onChange(fields.filter((x) => x.key !== f.key)) : undefined} />
      ))}
      <div className="row">
        <button type="button" className="btn" disabled={fields.length >= MAX_FIELDS} onClick={() => onChange([...fields, blankField()])}>Add a field</button>
      </div>
      <div className="field"><label htmlFor="mh-maxrows">Most rows one lab may return (optional)</label>
        <input id="mh-maxrows" type="number" min={1} max={MAX_ROWS} value={maxRows} onChange={(e) => onMaxRows(e.target.value)} /></div>
    </section>
  );
}
