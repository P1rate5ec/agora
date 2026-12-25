"use client";
import { useState } from "react";
import { traveling, type Package } from "@/lib/api/traveling";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Select } from "@/components/kit";
import { Fingerprint, sizeText } from "@/components/trustchecks/parts";

/** The code itself, one file at a time, as plain text. */
export function CodeViewer({ p }: { p: Package }) {
  const [path, setPath] = useState(p.code_files.some((f) => f.path === p.manifest.entrypoint) ? p.manifest.entrypoint : p.code_files[0]?.path ?? "");
  const code = useApi(() => (path ? traveling.code(p.package_id, path) : Promise.resolve(null)), [p.package_id, path]);
  if (!p.code_files.length) return null;
  return (
    <section className="card stack">
      <h2 className="kit-card-title">The code</h2>
      <p className="small muted">{p.code_files.length} {p.code_files.length === 1 ? "file" : "files"}. It starts with {p.manifest.entrypoint}.</p>
      {p.code_files.length > 1 && <div className="field"><label htmlFor="cv-file">File</label>
        <Select id="cv-file" value={path} onChange={setPath} options={p.code_files.map((f) => ({ value: f.path, label: `${f.path} (${sizeText(f.size)})` }))} /></div>}
      <Async state={code} skeleton="card">{(c) => !c ? null : (
        <div className="stack">
          {c.hidden_characters && <p role="alert" className="alert alert-error">This file has hidden characters that can make code look different from what it does. Do not approve it before you know why.</p>}
          {c.text === null ? <p className="notice">This file is not text, so it cannot be read here ({sizeText(c.size)}).</p>
            : <pre tabIndex={0} aria-label={`Code of ${c.path}`} className="small" style={{ overflow: "auto", maxHeight: "60vh", margin: 0, tabSize: 4 }}><code>{c.text}</code></pre>}
          {c.truncated && <p className="notice">Only the first part of this long file is shown.</p>}
        </div>
      )}</Async>
      <Fingerprint value={p.code_sha256} label="Fingerprint of all the code" />
    </section>
  );
}
