"use client";
import { useState } from "react";
import { SegmentedControl } from "@/components/kit";
import { download } from "@/lib/browserCrypto";
import type { MaterialBody } from "@/lib/api/ifwevanish";
import { blobB64, KEEP_MAX, sealFile, type SealedFile } from "./sealing";
import { Field, Problem, useAct } from "./parts";

export interface Material { sealed: SealedFile; keep: boolean; url: string; saved: boolean }

/** Why the material is not ready yet, or null. */
export function materialProblem(m: Material | null): string | null {
  if (!m) return "Choose what to deposit first.";
  if (m.keep) return null;
  if (!m.saved) return "Download the encrypted copy and put it where the recipients can reach it.";
  if (!/^https?:\/\/\S+$/i.test(m.url.trim())) return "Give the web address where the encrypted copy is (starting with https://).";
  return null;
}
export async function materialBody(m: Material): Promise<MaterialBody> {
  return m.keep ? { artifact_sha256: m.sealed.sha256, ciphertext_b64: await blobB64(m.sealed.blob) }
    : { artifact_sha256: m.sealed.sha256, ciphertext_location: { uri: m.url.trim() } };
}
const size = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

/** Choose a file or write instructions. It is encrypted here at once; small copies stay with Agora, bigger ones are
 * downloaded and stored by the depositor. */
export function MaterialPicker({ value, onChange }: { value: Material | null; onChange: (m: Material | null) => void }) {
  const [kind, setKind] = useState("file");
  const [text, setText] = useState("");
  const { busy, err, act } = useAct();

  async function seal(f: File) {
    onChange(null);
    await act(async () => {
      if (!f.size) throw new Error("This file is empty.");
      const sealed = await sealFile(f).catch(() => { throw new Error("This browser could not encrypt the file. If it is very large, split it or use a computer with more memory."); });
      onChange({ sealed, keep: sealed.size <= KEEP_MAX, url: "", saved: false });
    });
  }

  return (
    <div className="stack">
      <SegmentedControl label="What are you depositing?" value={kind} onChange={(v) => { setKind(v); onChange(null); }}
        options={[{ value: "file", label: "A file" }, { value: "text", label: "Written instructions" }]} />
      {kind === "file" ? (
        <Field label="File" hint="For several files, make one zip. Include how to run it: the recipients cannot ask you.">
          {(p) => <input {...p} type="file" onChange={(e) => { const f = e.target.files?.[0]; if (f) void seal(f); else onChange(null); }} />}
        </Field>
      ) : (
        <>
          <Field label="Instructions" hint="For example where the code and weights are, and how to run them.">
            {(p) => <textarea {...p} rows={6} value={text} onChange={(e) => { setText(e.target.value); if (value) onChange(null); }} />}
          </Field>
          <div><button type="button" className="btn" disabled={busy || !text.trim()} onClick={() => void seal(new File([text], "instructions.txt", { type: "text/plain" }))}>Encrypt these instructions</button></div>
        </>
      )}
      {busy && <p role="status" className="small muted">Encrypting on this device…</p>}
      <Problem text={err} />
      {value && (
        <div className="stack" aria-label="Encrypted copy" role="group">
          <p role="status" className="alert">Encrypted on this device: {value.sealed.name} ({size(value.sealed.size)}).{" "}
            {value.keep ? "Agora will keep the encrypted copy for the recipients." : "It is too large for Agora to keep, so you store the encrypted copy."}</p>
          {!value.keep && (
            <>
              <div><button type="button" className="btn btn-primary" onClick={() => { download(value.sealed.blob, "agora-deposit.enc"); onChange({ ...value, saved: true }); }}>
                {value.saved ? "Download again" : "Download the encrypted copy"}</button></div>
              <Field label="Web address of the encrypted copy" hint="Put it somewhere that outlives your group, for example a public archive. It is unreadable without the key. If the address stops working, a release cannot help the recipients.">
                {(p) => <input {...p} type="url" placeholder="https://" value={value.url} onChange={(e) => onChange({ ...value, url: e.target.value })} />}
              </Field>
            </>
          )}
        </div>
      )}
    </div>
  );
}
