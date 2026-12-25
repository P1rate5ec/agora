"use client";
import { useState, type FormEvent } from "react";
import { ApiError } from "@/lib/api/http";
import { vault } from "@/lib/api/vault";
import { useApi } from "@/lib/useApi";
import { encryptEntry, type Identity } from "@/lib/vault/crypto";
import { formatSize, safeFileName } from "@/lib/vault/entries";
import { SegmentedControl, Select } from "@/components/kit";
import { chosenFile } from "./download";

export const KIND_LABELS: Record<string, string> = { idea: "Idea", data: "Data", method: "Method", draft: "Draft", file: "File", other: "Other" };
const TITLE_MAX = 200;

/** A note or a file, encrypted in this browser before it is sent. */
export function NewEntry({ identity, onSaved }: { identity: Identity; onSaved: (stamped: boolean) => void }) {
  const limits = useApi(() => vault.limits(), []);
  const max = limits.data?.max_content_bytes;
  const [mode, setMode] = useState("note");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const file = chosenFile(form, "file");
    const title = String(fd.get("title") ?? "").trim();
    setBusy(true);
    setErr(null);
    try {
      let content: string | Uint8Array = String(fd.get("content") ?? "");
      let meta: Record<string, unknown> | undefined;
      if (mode === "file") {
        if (!file) throw new Error("Choose a file that is not empty");
        if (max && file.size > max) throw new Error(tooBig(file.size, max));
        content = new Uint8Array(await file.arrayBuffer());
        meta = { file: { name: safeFileName(file.name), type: file.type.slice(0, 100), size: file.size } };
      } else {
        const size = new TextEncoder().encode(content).length;
        if (!content.trim()) throw new Error("Write something first");
        if (max && size > max) throw new Error(tooBig(size, max));
      }
      const { body } = await encryptEntry(content, identity.publicKeyB64, { title: title || undefined, meta, kind: String(fd.get("kind") || (mode === "file" ? "file" : "idea")) });
      const made = await vault.create(body);
      form.reset();
      onSaved(!!made.timestamp);
    } catch (x) {
      setErr(x instanceof ApiError && x.status === 413 ? "That is too large for the vault." : x instanceof Error ? x.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card stack" onSubmit={save} aria-label="New vault entry">
      <h2>New entry</h2>
      <SegmentedControl label="What to add" value={mode} onChange={(m) => { setMode(m); setErr(null); }} options={[{ value: "note", label: "Note" }, { value: "file", label: "File" }]} />
      <div className="field"><label htmlFor="ve-title">Title (optional)</label><input id="ve-title" name="title" type="text" maxLength={TITLE_MAX} autoComplete="off" /></div>
      {mode === "note" ? (
        <>
          <div className="field"><label htmlFor="ve-content">Note</label><textarea id="ve-content" name="content" rows={6} required /></div>
          <div className="field">
            <label htmlFor="ve-kind">Kind</label>
            <Select id="ve-kind" name="kind" options={["idea", "data", "method", "draft", "other"].map((k) => ({ value: k, label: KIND_LABELS[k]! }))} />
          </div>
        </>
      ) : (
        <div className="field">
          <label htmlFor="ve-file">File</label>
          <input id="ve-file" name="file" type="file" aria-describedby="ve-file-h" />
          <span id="ve-file-h" className="hint">{max ? `Up to ${formatSize(max)}. ` : ""}Keep your own copy too: the vault is not a backup.</span>
        </div>
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <p className="small muted">The title, the text and the file name are encrypted in this browser. Agora sees the kind, the size and the time.</p>
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Encrypting…" : "Encrypt and save"}</button></div>
    </form>
  );
}

const tooBig = (size: number, max: number) => `That is ${formatSize(size)}; the vault takes up to ${formatSize(max)}. Split it, or save a smaller version.`;
