"use client";
// Writing and reading what is sealed: a text with an optional file. Packed in the browser (lib/blindvalidation/seal).
import { useId, useRef, useState } from "react";
import { fileBlob, MAX_TEXT, readFileForPackage, unpackB64, type Package, type PackedFile } from "@/lib/blindvalidation/seal";
import { download } from "@/lib/browserCrypto";
import { ErrorLine, messageOf, TextField } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";

export function PackageFields({ label, hint, value, onChange }: { label: string; hint: string; value: Package; onChange: (p: Package) => void }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [err, setErr] = useState<string | null>(null);
  async function pick(f: File | undefined) {
    setErr(null);
    if (!f) return;
    try { onChange({ ...value, file: await readFileForPackage(f) }); } catch (e) { setErr(messageOf(e)); if (input.current) input.current.value = ""; }
  }
  return (
    <>
      <TextField label={label} hint={hint} rows={6} max={MAX_TEXT} value={value.text} onChange={(text) => onChange({ ...value, text })} />
      <div className="field">
        <label htmlFor={id}>File (optional)</label>
        <input id={id} ref={input} type="file" aria-describedby={`${id}-h`} onChange={(e) => void pick(e.target.files?.[0])} />
        <p id={`${id}-h`} className="hint">Up to 480 kB. It is sealed together with the text.</p>
        {value.file && <p className="row"><span>{value.file.name}</span>
          <button type="button" className="btn btn-sm" onClick={() => { onChange({ ...value, file: null }); if (input.current) input.current.value = ""; }}>Remove file</button></p>}
        <ErrorLine error={err} />
      </div>
    </>
  );
}

export function FileButton({ file }: { file: PackedFile }) {
  return <button type="button" className="btn btn-sm" onClick={() => { const f = fileBlob(file); download(f.blob, f.name); }}>Download {file.name}</button>;
}

/** Sealed contents after they were opened. The words are another member's: always plain text, files only as downloads. */
export function PackageView({ b64, title, empty }: { b64: string | null; title: string; empty: string }) {
  const p = b64 ? unpackB64(b64) : null;
  return (
    <section className={css.box} aria-label={title}>
      <h3 style={{ fontSize: 16 }}>{title}</h3>
      {!p ? <p className="muted" style={{ margin: 0 }}>{empty}</p> : <>
        {p.text && <p className={css.text}>{p.text}</p>}
        {p.file && <p style={{ margin: "12px 0 0" }}><FileButton file={p.file} /></p>}
      </>}
    </section>
  );
}
