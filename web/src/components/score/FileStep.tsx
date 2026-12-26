"use client";
// Your side's files. The browser works out each file's fingerprint, lists them all, then uploads them one by one, so a
// file that was swapped on the way is refused.
import { useState } from "react";
import { score, type ScoreInfo, type ScoreProposal } from "@/lib/api/score";
import { sha256Hex } from "@/lib/browserCrypto";
import { ActionError, sizeText, useAction } from "@/components/trustchecks/parts";
import { groupId, label } from "./words";

const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$/;

export function fileProblem(files: { name: string; size: number }[], info: Pick<ScoreInfo, "max_files" | "max_file_bytes">, entry: string | null, have: string[] = []): string | null {
  if (!files.length) return "Choose at least one file.";
  if (files.length > info.max_files) return `Choose at most ${info.max_files} files.`;
  const odd = files.find((f) => !NAME.test(f.name));
  if (odd) return `Rename "${odd.name}": use letters, digits, dots, dashes and underscores, without spaces.`;
  const big = files.find((f) => f.size > info.max_file_bytes);
  if (big) return `"${big.name}" is ${sizeText(big.size)}. One file can be at most ${sizeText(info.max_file_bytes)} here.`;
  const empty = files.find((f) => !f.size);
  if (empty) return `"${empty.name}" is empty.`;
  if (entry && !have.includes(entry) && !files.some((f) => f.name === entry)) return `One file must be called ${entry}: it is the program that works out the numbers.`;
  return null;
}

export function FileStep({ p, info, onChange }: { p: ScoreProposal; info: ScoreInfo; onChange: (p: ScoreProposal) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [state, setState] = useState("");
  const { busy, error, act } = useAction();
  const model = p.your_side === "model";
  const entry = model ? info.entrypoint : null;
  const missing = p.my_files.filter((f) => !f.staged);

  const send = () => act(async () => {
    const problem = fileProblem(files, info, entry, p.my_files.filter((f) => f.staged).map((f) => f.name));
    if (problem) throw new Error(problem);
    const gid = groupId(p, p.your_side!);
    setState("Reading your files…");
    const items = [];
    for (const f of files) items.push({ name: f.name, sha256: await sha256Hex(f) });
    onChange(await score.listFiles(p.id, gid, items));
    try {
      for (const [i, f] of files.entries()) {
        setState(`Uploading ${i + 1} of ${files.length}: ${f.name}`);
        await score.uploadFile(p.id, gid, f.name, f);
      }
      setFiles([]);
    } finally {
      setState("");
      onChange(await score.get(p.id));
    }
  }, "Your files are in");

  return (
    <div className="stack">
      {model && entry && <HowItWorks p={p} entry={entry} />}
      {p.my_files.length > 0 && (
        <ul className="stack small" aria-label="Your files" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {p.my_files.map((f) => <li key={f.name} className="spread"><span style={{ overflowWrap: "anywhere" }}>{f.name}</span><span className="tag">{f.staged ? "Uploaded" : "Not uploaded yet"}</span></li>)}
        </ul>
      )}
      {missing.length > 0 && !busy && <p className="notice">An upload was cut off. Choose the missing files again, or other ones instead of them.</p>}
      <div className="field"><label htmlFor="sc-files">{p.my_files.length ? "Add or replace files" : model ? "Your model and its scoring program" : "Your data files"}</label>
        <input id="sc-files" type="file" multiple disabled={busy} onChange={(e) => setFiles([...(e.target.files ?? [])])} />
        <p className="small muted">Up to {info.max_files} files of {sizeText(info.max_file_bytes)} each. The other group only sees whether you are ready.{p.my_files.length > 0 && " A file with the same name is replaced; your other uploaded files stay."}</p>
      </div>
      {files.length > 0 && <ul className="small" style={{ margin: 0, paddingLeft: 20 }}>{files.map((f) => <li key={f.name} style={{ overflowWrap: "anywhere" }}>{f.name} ({sizeText(f.size)})</li>)}</ul>}
      <p role="status" className="small muted">{state}</p>
      <ActionError error={error} />
      <div className="row"><button type="button" className="btn btn-primary" disabled={busy || !files.length} onClick={() => void send()}>{busy ? "Uploading…" : "Upload these files"}</button></div>
    </div>
  );
}

function HowItWorks({ p, entry }: { p: ScoreProposal; entry: string }) {
  const sample = `{${p.schema.fields.map((f) => `"${f.name}": ${f.min.toFixed(f.decimals)}`).join(", ")}}`;
  return (
    <details>
      <summary className="small">How the program {entry} has to work</summary>
      <div className="stack small" style={{ marginTop: 8 }}>
        <p>It is a Python file that uses only Python&apos;s own library (nothing can be installed). It is started with one argument: the folder that holds the data files. Your model files are next to it.</p>
        <p>It prints one line with exactly the agreed numbers ({p.schema.fields.map((f) => label(f.name)).join(", ")}):</p>
        <pre className="small" tabIndex={0} style={{ overflowX: "auto", margin: 0 }}>{sample}</pre>
      </div>
    </details>
  );
}
