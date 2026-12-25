"use client";
import { useState, type ChangeEvent } from "react";
import { Select } from "@/components/kit/Select";
import { ConfirmButton } from "@/components/Confirm";
import { ApiError } from "@/lib/api/http";
import { manyhands, type DataSchema, type FieldSpec, type RowError, type Study } from "./api";
import { cellsFromCsv, csvHeader, errorText, limitsOf, MAX_ROWS, readRows, type Cells } from "./data";
import { message } from "./text";

const SHOWN = 30; // rows edited on screen; a longer CSV is checked whole and listed by row number

function Cell({ id, name, spec, value, bad, onChange }: { id: string; name: string; spec: FieldSpec; value: string; bad?: string; onChange: (v: string) => void }) {
  const choices = spec.type === "boolean" ? ["yes", "no"] : spec.type === "enum" ? spec.values ?? [] : null;
  return (
    <div className="field" style={{ flex: "1 1 150px" }}>
      <label htmlFor={id}>{name}{(spec.required ?? true) ? "" : " (optional)"}</label>
      {choices ? (
        <Select id={id} value={value} onChange={onChange} aria-describedby={`${id}-hint`}
          options={[{ value: "", label: "Choose…" }, ...[...new Set([...choices, ...(value ? [value] : [])])].map((v) => ({ value: v, label: v }))]} />
      ) : (
        <input id={id} value={value} inputMode={spec.type === "string" ? "text" : "decimal"} aria-invalid={!!bad}
          aria-describedby={`${id}-hint`} onChange={(e) => onChange(e.target.value)} />
      )}
      <span id={`${id}-hint`} className="hint">{bad ? <strong>Check this: {bad}</strong> : [spec.help, limitsOf(spec)].filter(Boolean).join(" · ")}</span>
    </div>
  );
}

const blank = (schema: DataSchema): Cells => Object.fromEntries(Object.keys(schema.fields).map((n) => [n, ""]));

/** A lab's data: a form made from the study's fields, or CSV pasted or uploaded into it. Sealed once. */
export function DataEntry({ study, onSubmitted }: { study: Study; onSubmitted: () => void | Promise<void> }) {
  const schema = study.data_schema;
  const [rows, setRows] = useState<Cells[]>(() => [blank(schema)]);
  const [csv, setCsv] = useState("");
  const [csvProblem, setCsvProblem] = useState<string | null>(null);
  const [exact, setExact] = useState(false);
  const [deviations, setDeviations] = useState("");
  const [errors, setErrors] = useState<RowError[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const change = (next: Cells[]) => { setRows(next); setErrors([]); setStatus(null); setProblem(null); };
  const bad = (i: number, name: string) => errors.find((e) => e.row === i + 1 && e.field === name)?.message;

  function load(text: string) {
    const out = cellsFromCsv(schema, text);
    setCsvProblem(out.problem);
    if (out.problem) return;
    change(out.cells);
    const found = readRows(schema, out.cells).errors;
    setErrors(found);
    setStatus(`Loaded ${out.cells.length} row${out.cells.length === 1 ? "" : "s"} from CSV.${found.length ? " Some need fixing." : ""}`);
  }
  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 3_000_000) return setCsvProblem("That file is too large (3 MB at most).");
    try {
      const text = await file.text();
      setCsv(text);
      load(text);
    } catch { setCsvProblem("Could not read that file."); }
  }
  function template() {
    const url = URL.createObjectURL(new Blob([csvHeader(schema)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "many-hands-data.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  async function check(): Promise<boolean> {
    const local = readRows(schema, rows);
    setErrors(local.errors);
    setProblem(null);
    if (local.errors.length) { setStatus(null); return false; }
    try {
      const out = await manyhands.check(study.id, local.rows);
      setErrors(out.errors);
      setStatus(out.ok ? `All ${local.rows.length} rows pass the checks. Nothing has been sent in yet.` : null);
      return out.ok;
    } catch (e) { setProblem(message(e)); return false; }
  }
  async function submit() {
    const listed = deviations.split("\n").map((x) => x.trim()).filter(Boolean);
    if (!exact && !listed.length) return setProblem("Either tick that you followed the protocol exactly, or list what differed.");
    if (!(await check())) return;
    try {
      await manyhands.submit(study.id, readRows(schema, rows).rows, study.protocol_version, exact ? [] : listed);
      await onSubmitted();
    } catch (e) {
      const list = e instanceof ApiError ? (e.detail as { errors?: RowError[] } | undefined)?.errors : undefined;
      if (list) setErrors(list);
      else setProblem(message(e));
    }
  }

  return (
    <section className="stack" aria-labelledby="mh-data">
      <h2 id="mh-data" className="gh">Your lab&apos;s data</h2>
      <p className="hint">Only you can read these rows until the results are released. You can submit once.</p>
      <details className="card">
        <summary>Paste or upload CSV</summary>
        <div className="stack" style={{ marginTop: 12 }}>
          <div className="field"><label htmlFor="mh-csv">CSV, with the field names on the first line</label>
            <textarea id="mh-csv" rows={6} value={csv} placeholder={csvHeader(schema)} onChange={(e) => setCsv(e.target.value)} /></div>
          <div className="row">
            <button type="button" className="btn" onClick={() => load(csv)} disabled={!csv.trim()}>Load rows</button>
            <button type="button" className="btn btn-ghost" onClick={template}>Download empty CSV</button>
          </div>
          <div className="field"><label htmlFor="mh-file">Or choose a CSV file</label>
            <input id="mh-file" type="file" accept=".csv,.tsv,.txt,text/csv" onChange={upload} /></div>
          {csvProblem && <p className="alert" role="alert">{csvProblem}</p>}
        </div>
      </details>
      {rows.slice(0, SHOWN).map((row, i) => (
        <fieldset key={i} className="card" aria-label={`Row ${i + 1}`}>
          <div className="spread">
            <strong>Row {i + 1}</strong>
            {rows.length > 1 && <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove row ${i + 1}`}
              onClick={() => change(rows.filter((_, j) => j !== i))}>Remove</button>}
          </div>
          <div className="row" style={{ alignItems: "flex-start" }}>
            {Object.entries(schema.fields).map(([name, spec], k) => (
              <Cell key={name} id={`mh-r${i}-${k}`} name={name} spec={spec} value={row[name] ?? ""} bad={bad(i, name)}
                onChange={(v) => change(rows.map((r, j) => (j === i ? { ...r, [name]: v } : r)))} />
            ))}
          </div>
        </fieldset>
      ))}
      {rows.length > SHOWN && <p className="notice">{rows.length - SHOWN} more rows are loaded and will be sent. To change them, edit the CSV and load it again.</p>}
      <div className="row">
        <button type="button" className="btn" disabled={rows.length >= (schema.max_rows ?? MAX_ROWS)} onClick={() => change([...rows, blank(schema)])}>Add a row</button>
      </div>
      <label className="check"><input type="checkbox" checked={exact} onChange={(e) => { setExact(e.target.checked); setProblem(null); }} /> We followed the protocol exactly</label>
      {!exact && (
        <div className="field"><label htmlFor="mh-dev">What differed, one per line</label>
          <textarea id="mh-dev" rows={3} value={deviations} onChange={(e) => { setDeviations(e.target.value); setProblem(null); }} /></div>
      )}
      {!!errors.length && (
        <div className="alert" role="alert">
          <p>Fix {errors.length === 1 ? "this" : `these ${errors.length} problems`} first:</p>
          <ul>{errors.slice(0, 20).map((e, i) => <li key={i}>{errorText(e)}</li>)}</ul>
          {errors.length > 20 && <p>and {errors.length - 20} more.</p>}
        </div>
      )}
      {problem && <p className="alert" role="alert">{problem}</p>}
      {status && <p className="notice" role="status">{status}</p>}
      <div className="row">
        <button type="button" className="btn" onClick={() => void check()}>Check the rows</button>
        <ConfirmButton label="Seal and submit" className="btn-primary" danger={false} yesLabel="Yes, seal it"
          question={`Send ${rows.length} row${rows.length === 1 ? "" : "s"}? They cannot be changed afterwards.`} onConfirm={submit} />
      </div>
    </section>
  );
}
