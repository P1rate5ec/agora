"use client";
import type { Package, Result } from "@/lib/api/traveling";
import { toCsv } from "@/lib/tarball";
import { When } from "@/lib/format/When";
import { Fingerprint, ScrollTable } from "@/components/trustchecks/parts";
import css from "@/components/trustchecks/table.module.css";

function saveCsv(p: Package, r: Result) {
  const url = URL.createObjectURL(new Blob([toCsv(r.columns, r.rows ?? [])], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `${p.title.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "result"}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** One results table. Hidden cells say so in words, not only with an empty box. */
export function ResultCard({ p, r }: { p: Package; r: Result }) {
  const counts = new Set(p.manifest.output_schema.columns.filter((c) => c.type !== "category").map((c) => c.name));
  return (
    <div className="stack">
      {r.rows ? (
        <ScrollTable label="Results table">
          <table className={css.table}>
            <thead><tr>{r.columns.map((c) => <th key={c} scope="col">{c.replaceAll("_", " ")}</th>)}</tr></thead>
            <tbody>{r.rows.map((row, i) => (
              <tr key={i}>{row.map((v, j) => (
                <td key={j} style={{ overflowWrap: "anywhere" }}>{v === null ? <span className="muted">{r.suppressed_cells > 0 && counts.has(r.columns[j]!) ? "hidden" : "empty"}</span> : typeof v === "boolean" ? (v ? "yes" : "no") : typeof v === "number" ? v.toLocaleString("en", { maximumFractionDigits: 10 }) : v}</td>
              ))}</tr>
            ))}</tbody>
          </table>
        </ScrollTable>
      ) : null}
      {r.rows?.length === 0 && <p className="muted">The table has no rows.</p>}
      {r.suppressed_cells > 0 && <p className="small muted">{r.suppressed_cells} {r.suppressed_cells === 1 ? "value is" : "values are"} hidden because fewer than {p.min_count} records are behind the row, or because {r.suppressed_cells === 1 ? "it" : "they"} would give a hidden number away.</p>}
      {r.status === "released" && (
        <div className="row">
          {r.rows && <button type="button" className="btn btn-sm" onClick={() => saveCsv(p, r)}>Save as a table file (CSV)</button>}
          {r.decided_at && <span className="small muted">Released on <When at={r.decided_at} day /></span>}
        </div>
      )}
      {r.sha256 && r.rows && <Fingerprint value={r.sha256} label="Fingerprint of this table" />}
    </div>
  );
}
