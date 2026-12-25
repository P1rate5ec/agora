"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { traveling, type Dataset, type Manifest, type TravelingInfo } from "@/lib/api/traveling";
import { useApi } from "@/lib/useApi";
import { EmptyState, Select } from "@/components/kit";
import { Async } from "@/components/ui";
import { ActionError, useAction } from "@/components/trustchecks/parts";
import { CodePicker, packCode, type Picked } from "./CodePicker";
import { ColumnRows, startRows, toColumns, type ColumnRow } from "./ColumnRows";
import { LANGUAGE, sampleOutput } from "./words";

const ENDINGS: Record<string, RegExp> = { python: /\.py$/i, r: /\.r$/i, julia: /\.jl$/i };

export function NewRequest({ info, linkedGroup }: { info: TravelingInfo; linkedGroup: string | null }) {
  const [group] = useState(linkedGroup ?? undefined);
  const sets = useApi(async () => {
    const all = await traveling.datasets();
    const more = group ? await traveling.datasets(group).catch(() => []) : [];
    const seen = new Set<string>();
    return [...more, ...all].filter((d) => !d.mine && d.ready && !seen.has(d.dataset_id) && seen.add(d.dataset_id));
  }, [group]);
  return (
    <Async state={sets} skeleton="field" empty={(d) => !d.length}
      emptyState={<EmptyState glyph="travel" title="No data is offered yet" text="A group first has to offer a dataset here. If you know a private group with data, ask one of its admins for their link to this page." />}>
      {(list) => <RequestForm info={info} sets={list} first={group ? list.find((d) => d.owner_group_id === group) : undefined} />}
    </Async>
  );
}

function RequestForm({ info, sets, first }: { info: TravelingInfo; sets: Dataset[]; first?: Dataset }) {
  const router = useRouter();
  const [ds, setDs] = useState(first?.dataset_id ?? "");
  const [title, setTitle] = useState("");
  const [why, setWhy] = useState("");
  const [language, setLanguage] = useState(info.languages[0] ?? "python");
  const [files, setFiles] = useState<Picked[]>([]);
  const [entry, setEntry] = useState("");
  const [rows, setRows] = useState<ColumnRow[]>(startRows);
  const [maxRows, setMaxRows] = useState("50");
  const [step, setStep] = useState("");
  const { busy, error, act, setError } = useAction();
  const set = sets.find((d) => d.dataset_id === ds);
  const programs = files.filter((f) => (ENDINGS[language] ?? /./).test(f.path));
  const start = programs.some((f) => f.path === entry) ? entry : programs.length === 1 ? programs[0]!.path : "";
  const table = toColumns(rows);
  const manifest = (): Manifest => {
    const columns = "columns" in table ? table.columns : [];
    return { language, entrypoint: start, allow_free_text: columns.some((c) => c.type === "text"), output_schema: { columns, max_rows: Number(maxRows) } };
  };

  async function send() {
    if (!set) return setError("Choose the data first.");
    if (!title.trim()) return setError("Give it a title.");
    if (!files.length) return setError("Choose your code files.");
    if (!start) return setError(programs.length ? "Choose which file starts the analysis." : `None of the files is a ${LANGUAGE[language] ?? language} program.`);
    if ("problem" in table) return setError(table.problem);
    if (!/^\d+$/.test(maxRows) || Number(maxRows) < 1 || Number(maxRows) > info.max_rows) return setError(`The number of rows must be 1 to ${info.max_rows}.`);
    await act(async () => {
      try {
        setStep("Packing your code…");
        const { archive, sha } = await packCode(files, info.max_files, info.max_file_bytes);
        const p = await traveling.submit({ owner_group_id: set.owner_group_id, title: title.trim(), description: why.trim(), data_ref: set.dataset_id, code_sha256: sha, manifest: manifest() });
        setStep("Sending your code…");
        // If the upload is cut off, the request page asks for the same files again.
        await traveling.uploadArchive(p.package_id, archive).catch(() => undefined);
        router.push(`/traveling-analysis/${encodeURIComponent(p.package_id)}`);
      } finally {
        setStep("");
      }
    });
  }

  return (
    <form className="card stack" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <ol className="small muted" style={{ margin: 0, paddingLeft: 20 }}>
        <li>You send code and say what table you want back.</li>
        <li>The data&apos;s group reads the code and says yes or no.</li>
        <li>They run it next to their data, look at the table, and release it or not.</li>
      </ol>
      <div className="field"><label htmlFor="ta-ds">Data to work on</label>
        <Select id="ta-ds" value={ds} onChange={setDs} placeholder="Choose data a group offers…" options={sets.map((d) => ({ value: d.dataset_id, label: `${d.title}${d.group_name ? ` (${d.group_name})` : ""}` }))} />
        {set?.description && <p className="small muted" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{set.description}</p>}</div>
      <div className="field"><label htmlFor="ta-title">Title</label><input id="ta-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} placeholder="Average score by region" /></div>
      <div className="field"><label htmlFor="ta-why">What you want to find out, and why (optional)</label><textarea id="ta-why" rows={3} maxLength={4000} value={why} onChange={(e) => setWhy(e.target.value)} /></div>
      {info.languages.length > 1 && <div className="field"><label htmlFor="ta-lang">Language</label><Select id="ta-lang" value={language} onChange={setLanguage} options={info.languages.map((l) => ({ value: l, label: LANGUAGE[l] ?? l }))} /></div>}
      <CodePicker files={files} onChange={setFiles} disabled={busy} />
      {programs.length > 1 && <div className="field"><label htmlFor="ta-entry">Which file starts the analysis?</label><Select id="ta-entry" value={start} onChange={setEntry} options={programs.map((f) => ({ value: f.path, label: f.path }))} /></div>}
      <ColumnRows rows={rows} onChange={setRows} max={info.max_columns} />
      <div className="field"><label htmlFor="ta-rows">At most this many rows</label><input id="ta-rows" type="number" min={1} max={info.max_rows} value={maxRows} onChange={(e) => setMaxRows(e.target.value)} /></div>
      <details><summary className="small">How your code has to work</summary>
        <div className="stack small" style={{ marginTop: 8 }}>
          <p>It is started with one argument: the folder with the data files. It can use only {LANGUAGE[language] ?? language}&apos;s own library, and it has no internet.</p>
          <p>It prints one line, the table, like this:</p>
          <pre tabIndex={0} style={{ overflowX: "auto", margin: 0 }}>{sampleOutput(manifest())}</pre>
        </div>
      </details>
      <p className="notice">Do not use this for health records or other data that the law protects specially.</p>
      <p role="status" className="small muted">{step}</p>
      <ActionError error={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send this analysis"}</button></div>
    </form>
  );
}
