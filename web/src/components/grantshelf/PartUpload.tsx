"use client";
import { useState, type FormEvent } from "react";
import { grantshelf, type OwnGrant, type Part, type ShelfInfo } from "@/lib/api/grantshelf";
import { encryptEntry, type Identity } from "@/lib/vault/crypto";
import { asText, formatSize, previewKind } from "@/lib/vault/entries";
import { chosenFile } from "@/components/vault/download";
import { Select } from "@/components/kit";
import { message, PART_LABELS, PARTS } from "./shared";

/**
 * Paste the redacted text, tick every point of the checklist, encrypt and upload. Text only, on purpose: it can be shown
 * view-only with the watermark, and it carries no hidden author name, comments or tracked changes as a PDF or Word file does.
 */
export function PartUpload({ grant, identity, info, onDone, onCancel }: { grant: OwnGrant; identity: Identity; info: ShelfInfo; onDone: (p: Part) => void; onCancel: () => void }) {
  const [part, setPart] = useState<Part>(PARTS.find((p) => !grant.offers.includes(p)) ?? "aims_page");
  const [text, setText] = useState("");
  const [ticked, setTicked] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const all = ticked.length === info.checklist.length;

  async function load(form: HTMLFormElement) {
    const f = chosenFile(form, "file");
    if (!f) return;
    setErr(null);
    const bytes = new Uint8Array(await f.arrayBuffer());
    if (previewKind({ file: { name: f.name.endsWith(".txt") ? f.name : `${f.name}.txt`, type: "text/plain", size: f.size }, bytes }) !== "text") {
      setErr("That is not a plain text file. Open it, copy the text and paste it here: a PDF or Word file can carry your name and old comments where you do not see them.");
      return;
    }
    setText(asText(bytes));
  }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErr(null);
    const size = new TextEncoder().encode(text).length;
    if (!text.trim()) { setErr("Paste the text first"); return; }
    if (size > info.max_content_bytes) { setErr(`That is ${formatSize(size)}; a part can have up to ${formatSize(info.max_content_bytes)}.`); return; }
    if (!all) { setErr("Go through the checklist and tick every point"); return; }
    setBusy(true);
    try {
      const { body } = await encryptEntry(text, identity.publicKeyB64);
      await grantshelf.upload(grant.id, part, body);
      onDone(part);
    } catch (x) {
      setErr(message(x));
      setBusy(false);
    }
  }
  return (
    <form className="vault-panel stack" onSubmit={save} aria-label="Add a text to lend">
      <div className="field"><label htmlFor="pu-part">Part</label>
        <Select id="pu-part" value={part} onChange={(v) => setPart(v as Part)} options={PARTS.map((p) => ({ value: p, label: `${PART_LABELS[p]}${grant.offers.includes(p) ? " (replace)" : ""}` }))} /></div>
      {grant.offers.includes(part) && <p role="note" className="alert alert-warning small">Replacing it ends every running loan of the old text.</p>}
      <div className="field"><label htmlFor="pu-text">Text, with private details removed</label>
        <textarea id="pu-text" rows={10} value={text} onChange={(e) => setText(e.target.value)} /></div>
      <div className="field"><label htmlFor="pu-file">Or load a plain text file</label>
        <input id="pu-file" name="file" type="file" accept=".txt,.md,.tex,text/plain" onChange={(e) => void load(e.currentTarget.form!)} /></div>
      <fieldset className="stack">
        <legend>Before you lend it</legend>
        {info.checklist.map((c, i) => (
          <label key={c} className="check small"><input type="checkbox" checked={ticked.includes(i)} onChange={() => setTicked((t) => (t.includes(i) ? t.filter((x) => x !== i) : [...t, i]))} /> <span>{c}</span></label>
        ))}
        <p className="small muted">Also look for your own name, your group, your institution and links in the text: a borrower would learn who you are.</p>
      </fieldset>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row">
        <button className="btn btn-primary" disabled={busy || !all}>{busy ? "Encrypting…" : "Encrypt and put on the shelf"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
