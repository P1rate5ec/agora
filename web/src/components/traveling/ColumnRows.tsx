"use client";
import type { Column, ColumnType } from "@/lib/api/traveling";
import { Select } from "@/components/kit";
import { machineName, TYPES } from "./words";

export interface ColumnRow { name: string; type: ColumnType; values: string }
export const startRows = (): ColumnRow[] => [{ name: "", type: "category", values: "" }, { name: "People", type: "count", values: "" }];

/** The rows as the server wants them, or what is wrong in plain words. */
export function toColumns(rows: ColumnRow[]): { columns: Column[] } | { problem: string } {
  const columns: Column[] = [];
  for (const [i, r] of rows.entries()) {
    const name = machineName(r.name);
    const which = r.name.trim() ? `"${r.name.trim()}"` : `Column ${i + 1}`;
    if (!name) return { problem: `${which} needs a name with at least one letter (a to z).` };
    if (columns.some((c) => c.name === name)) return { problem: `Two columns are both called ${which}.` };
    const values = [...new Set(r.values.split(",").map((v) => v.trim()).filter(Boolean))];
    if (r.type === "category" && values.some((v) => v.length > 64)) return { problem: `${which}: a label can be at most 64 characters.` };
    if (values.length > 200) return { problem: `${which}: at most 200 labels.` };
    columns.push({ name, type: r.type, ...(r.type === "category" && values.length ? { values } : {}) });
  }
  if (columns.some((c) => ["int", "float", "bool"].includes(c.type)) && !columns.some((c) => c.type === "count")) {
    return { problem: "Add a column that counts how many records are behind each row, so that small groups can be hidden." };
  }
  return { columns };
}

export function ColumnRows({ rows, onChange, max }: { rows: ColumnRow[]; onChange: (r: ColumnRow[]) => void; max: number }) {
  const put = (i: number, part: Partial<ColumnRow>) => onChange(rows.map((r, k) => (k === i ? { ...r, ...part } : r)));
  return (
    <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend style={{ padding: 0, marginBottom: 6 }}>The results table you want back</legend>
      <p className="small muted">Only a table with exactly these columns can come back. Anything else is blocked.</p>
      {rows.map((r, i) => {
        const help = TYPES.find((t) => t.value === r.type)?.help;
        return (
          <div key={i} role="group" aria-label={`Column ${i + 1}`} className="card stack">
            <div className="row" style={{ alignItems: "flex-end" }}>
              <div className="field" style={{ flex: "1 1 150px", minWidth: 0 }}><label htmlFor={`tc-${i}`}>Column name</label>
                <input id={`tc-${i}`} value={r.name} maxLength={64} placeholder={r.type === "category" ? "Region" : "Mean score"} onChange={(e) => put(i, { name: e.target.value })} /></div>
              <div className="field" style={{ flex: "1 1 170px", minWidth: 0 }}><label htmlFor={`tt-${i}`}>What it holds</label>
                <Select id={`tt-${i}`} value={r.type} onChange={(v) => put(i, { type: v as ColumnType })} options={TYPES.map((t) => ({ value: t.value, label: t.label }))} /></div>
            </div>
            {help && <p className="small muted">{help}</p>}
            {r.type === "category" && (
              <div className="field"><label htmlFor={`tv-${i}`}>Allowed labels, with commas between (optional, but easier to approve)</label>
                <input id={`tv-${i}`} value={r.values} placeholder="north, south, west" onChange={(e) => put(i, { values: e.target.value })} /></div>
            )}
            <div className="spread">
              <span className="small muted">{machineName(r.name) ? <>Your code prints it as <code>{machineName(r.name)}</code></> : ""}</span>
              {rows.length > 1 && <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove column ${i + 1}`} onClick={() => onChange(rows.filter((_, k) => k !== i))}>Remove</button>}
            </div>
          </div>
        );
      })}
      {rows.length < max && <div><button type="button" className="btn btn-sm" onClick={() => onChange([...rows, { name: "", type: "float", values: "" }])}>Add a column</button></div>}
    </fieldset>
  );
}
