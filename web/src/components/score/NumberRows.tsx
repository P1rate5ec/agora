"use client";
import type { SheetField } from "@/lib/api/score";
import { Select } from "@/components/kit";
import { machineName } from "./words";

/** One number on the score sheet, as it is typed. */
export interface NumberRow { name: string; min: string; max: string; decimals: string }
export const emptyRow = (): NumberRow => ({ name: "", min: "0", max: "1", decimals: "2" });

/** The rows as the server wants them, or what is wrong in plain words. */
export function toFields(rows: NumberRow[]): { fields: SheetField[] } | { problem: string } {
  const fields: SheetField[] = [];
  for (const [i, r] of rows.entries()) {
    const name = machineName(r.name);
    const [min, max] = [Number(r.min), Number(r.max)];
    const which = r.name.trim() ? `"${r.name.trim()}"` : `Number ${i + 1}`;
    if (!name) return { problem: `${which} needs a name with at least one letter (a to z).` };
    if (fields.some((f) => f.name === name)) return { problem: `Two numbers are both called ${which}.` };
    if (!r.min.trim() || !r.max.trim() || !Number.isFinite(min) || !Number.isFinite(max) || Math.abs(min) > 1e9 || Math.abs(max) > 1e9) return { problem: `${which} needs a lowest and a highest value.` };
    if (min >= max) return { problem: `${which}: the lowest value must be below the highest.` };
    const decimals = Number(r.decimals);
    if ((max - min) * 10 ** decimals > 1_000_000) return { problem: `${which} is too precise: a number that fine could hide data. Use fewer decimals or a smaller range.` };
    fields.push({ name, min, max, decimals });
  }
  return { fields };
}

export function NumberRows({ rows, onChange, maxRows, maxDecimals }: { rows: NumberRow[]; onChange: (r: NumberRow[]) => void; maxRows: number; maxDecimals: number }) {
  const put = (i: number, part: Partial<NumberRow>) => onChange(rows.map((r, k) => (k === i ? { ...r, ...part } : r)));
  return (
    <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend style={{ padding: 0, marginBottom: 6 }}>Numbers on the score sheet</legend>
      <p className="small muted">Only these numbers can come out, inside these limits and rounded. Nothing else leaves.</p>
      {rows.map((r, i) => (
        <div key={i} role="group" aria-label={`Number ${i + 1}`} className="card stack">
          <div className="field"><label htmlFor={`sn-${i}`}>Name</label>
            <input id={`sn-${i}`} value={r.name} maxLength={40} placeholder="Accuracy" onChange={(e) => put(i, { name: e.target.value })} aria-describedby={`snh-${i}`} />
            {machineName(r.name) && <p id={`snh-${i}`} className="small muted">The program prints it as <code>{machineName(r.name)}</code></p>}
          </div>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <div className="field" style={{ flex: "1 1 80px", minWidth: 0 }}><label htmlFor={`sl-${i}`}>Lowest</label><input id={`sl-${i}`} type="number" step="any" value={r.min} onChange={(e) => put(i, { min: e.target.value })} /></div>
            <div className="field" style={{ flex: "1 1 80px", minWidth: 0 }}><label htmlFor={`sh-${i}`}>Highest</label><input id={`sh-${i}`} type="number" step="any" value={r.max} onChange={(e) => put(i, { max: e.target.value })} /></div>
            <div className="field" style={{ flex: "1 1 140px", minWidth: 0 }}><label htmlFor={`sd-${i}`}>Decimals</label>
              <Select id={`sd-${i}`} value={r.decimals} onChange={(v) => put(i, { decimals: v })} options={Array.from({ length: maxDecimals + 1 }, (_, d) => ({ value: String(d), label: d ? String(d) : "Whole number" }))} />
            </div>
          </div>
          {rows.length > 1 && <div><button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove number ${i + 1}`} onClick={() => onChange(rows.filter((_, k) => k !== i))}>Remove</button></div>}
        </div>
      ))}
      {rows.length < maxRows && <div><button type="button" className="btn btn-sm" onClick={() => onChange([...rows, emptyRow()])}>Add a number</button></div>}
    </fieldset>
  );
}
