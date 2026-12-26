"use client";
import type { PublicScore, SheetField } from "@/lib/api/score";
import { Fingerprint, ScrollTable } from "@/components/trustchecks/parts";
import { toast } from "@/components/kit";
import css from "@/components/trustchecks/table.module.css";
import { label, rangeText } from "./words";

/** The numbers, readable: name, value, and the limits agreed before the run. */
export function SheetTable({ fields, sheet }: { fields: SheetField[]; sheet: Record<string, number> | null }) {
  return (
    <ScrollTable label="Score sheet">
      <table className={css.table}>
        <thead><tr><th scope="col">Number</th>{sheet && <th scope="col">Result</th>}<th scope="col">Agreed limits</th></tr></thead>
        <tbody>
          {fields.map((f) => (
            <tr key={f.name}><th scope="row">{label(f.name)}</th>
              {sheet && <td><strong>{(sheet[f.name] ?? 0).toLocaleString("en", { minimumFractionDigits: f.decimals, maximumFractionDigits: f.decimals })}</strong></td>}
              <td className="small muted">{rangeText(f)}</td></tr>
          ))}
        </tbody>
      </table>
    </ScrollTable>
  );
}

/** What anyone with the link sees of a public, signed score. */
export function PublicSheet({ p }: { p: PublicScore }) {
  return (
    <section className="card stack">
      <p>Two groups agreed on these numbers before the test, then both signed the result.</p>
      <SheetTable fields={p.schema.fields} sheet={p.sheet} />
      <Measured metrics={p.metrics} />
      <Fingerprint value={p.sheet_sha256} label="Fingerprint of this sheet" />
      <p className="small muted">A score says how this model did on this data, once. It does not prove how it does elsewhere.</p>
    </section>
  );
}

export function Measured({ metrics }: { metrics: string[] }) {
  return <div className="stack" style={{ gap: 4 }}><h3 className="small muted" style={{ margin: 0 }}>What was measured</h3><ul style={{ margin: 0, paddingLeft: 20 }}>{metrics.map((m) => <li key={m} style={{ overflowWrap: "anywhere" }}>{m}</li>)}</ul></div>;
}

export function CopyPublicLink({ id }: { id: string }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/score/${encodeURIComponent(id)}`);
      toast("Link copied");
    } catch {
      toast({ message: "Could not copy the link.", tone: "error" });
    }
  }
  return <button type="button" className="btn btn-sm" onClick={() => void copy()}>Copy the public link</button>;
}
