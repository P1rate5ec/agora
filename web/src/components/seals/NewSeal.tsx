"use client";
import { useState, type FormEvent } from "react";
import { SwitchRow } from "@/components/kit/Controls";
import { Choices, ErrorLine, Field, FilePick, Next, fileName, toBase64, useAct, type HashedFile } from "@/components/evidence/parts";
import { PeoplePicker, type Person } from "@/components/evidence/PeoplePicker";
import s from "@/components/evidence/evidence.module.css";
import { MAX_STORED_BYTES, seals, type RuleIn, type SealView } from "@/lib/api/seals";
import { download } from "@/lib/browserCrypto";
import { BLINDED, blind, newCode, textSha256 } from "@/lib/evidence/proof";
import { sizeLabel } from "@/lib/evidence/fingerprint";
import { invalidate } from "@/lib/queryCache";

type RuleKind = "none" | "date" | "people" | "quiet";
const today = () => new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);

/** Seal a file or a text. Fingerprint and secret code are made in the browser. */
export function NewSeal({ onDone }: { onDone: (x: SealView) => void }) {
  const [what, setWhat] = useState<"file" | "text">("file");
  const [file, setFile] = useState<HashedFile | null>(null);
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [keep, setKeep] = useState(false);
  const [codeWith, setCodeWith] = useState<"agora" | "me">("agora");
  const [rule, setRule] = useState<RuleKind>("none");
  const [date, setDate] = useState("");
  const [approvers, setApprovers] = useState<Person[]>([]);
  const [needed, setNeeded] = useState("");
  const [recipients, setRecipients] = useState<Person[]>([]);
  const [days, setDays] = useState("90");
  const [saved, setSaved] = useState<{ x: SealView; code: string; got: boolean } | null>(null);
  const { busy, error, setError, run } = useAct();

  const size = what === "file" ? file?.size ?? 0 : new Blob([text]).size;
  const tooBig = keep && size > MAX_STORED_BYTES;

  function policy(): RuleIn | null {
    if (rule === "none") return null;
    const to = recipients.map((p) => p.user_id);
    if (rule === "quiet") return { type: "inactivity", inactive_days: Number(days), recipients: to };
    const not_before = date ? new Date(`${date}T00:00:00`).toISOString() : null;
    if (rule === "date") return { type: "all_of", not_before, recipients: to };
    const k = Number(needed || approvers.length);
    return { type: k < approvers.length ? "k_of_n" : "all_of", approvers: approvers.map((p) => p.user_id), k, not_before, recipients: to };
  }
  function problem(): string | null {
    if (what === "file" ? !file : !text.trim()) return what === "file" ? "Choose the file you want to seal." : "Write the text you want to seal.";
    if (tooBig) return `Agora keeps at most ${sizeLabel(MAX_STORED_BYTES)}. Turn "Keep the content with Agora" off for this one.`;
    if (rule === "date" && !date) return "Choose the day it opens.";
    if (rule === "people" && !approvers.length) return "Choose at least one person who has to approve.";
    if (rule === "quiet" && !recipients.length) return "Choose at least one person who can open it if you go quiet.";
    if (rule === "date" && !recipients.length) return "Choose at least one person who can open it.";
    return null;
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const p = problem();
    if (p) { setError(p); return; }
    await run(async () => {
      const base = { title: title.trim() || (what === "file" ? file!.name : text.trim().slice(0, 60)), note: note.trim() || undefined, kind: what === "file" ? "document" : "idea",
        meta: what === "file" ? { filename: file!.name } : { filename: "sealed-text.txt" }, release_policy: policy() };
      let x: SealView;
      if (keep) {
        x = await seals.createStored({ ...base, payload_b64: await toBase64(what === "file" ? file!.file : text) });
      } else {
        const code = newCode();
        x = await seals.createHash({ ...base, sha256: blind(what === "file" ? file!.sha256 : textSha256(text), code), commit_alg: BLINDED, ...(codeWith === "agora" ? { salt: code } : {}) });
        if (codeWith === "me") { invalidate(["seals"]); setSaved({ x, code, got: false }); return; }
      }
      invalidate(["seals"]);
      onDone(x);
    }, "Sealed");
  }

  if (saved) {
    const save = () => run(async () => {
      const proof = await seals.proof(saved.x.seal_id);
      download(new Blob([JSON.stringify({ ...proof, blinding: { commit_alg: BLINDED, salt: saved.code } }, null, 2)], { type: "application/json" }), fileName(saved.x.title, "-proof-with-code.json"));
      setSaved({ ...saved, got: true });
    });
    return (
      <section className="card stack" aria-label="Save your secret code">
        <h2 className="flush">Sealed. Now save your secret code</h2>
        <p className="flush">You chose to keep the code yourself. It is inside this proof file. Agora does not have it, so without this file nobody, you included, can show what was sealed.</p>
        <ErrorLine text={error} />
        <div className={s.actions}>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save()}>Download proof and code</button>
          <button type="button" className="btn" disabled={!saved.got} onClick={() => onDone(saved.x)}>I saved it, continue</button>
        </div>
      </section>
    );
  }

  return (
    <form className="stack" onSubmit={submit} aria-label="New seal" noValidate>
      <section className="card stack">
        <Choices legend="What do you want to seal?" name="seal-what" value={what} onChange={setWhat} options={[
          { value: "file", label: "A file", hint: "Any kind. Later you need exactly this file to show the match." },
          { value: "text", label: "A short text", hint: "An idea or a note. You get a copy to keep." }]} />
        {what === "file" ? <FilePick label="File" value={file} onChange={(f) => { setFile(f); setError(null); }}
          hint={keep ? "The file is sent to Agora and stored encrypted, because you chose to keep a copy there." : undefined} />
          : <Field id="seal-text" label="Text" hint={keep ? "The text is sent to Agora and stored encrypted." : "Stays in this browser. Copy or download it now; Agora cannot give it back."}>
              <textarea id="seal-text" rows={6} value={text} onChange={(e) => setText(e.target.value)} aria-describedby="seal-text-hint" />
            </Field>}
        {what === "text" && !keep && text.trim() && <div><button type="button" className="btn btn-sm" onClick={() => download(new Blob([text], { type: "text/plain" }), "sealed-text.txt")}>Download the text</button></div>}
        <Field id="seal-title" label="Name" hint={rule === "none" ? "Only you see it." : "The people in the rule see it too, so do not give the content away."}>
          <input id="seal-title" type="text" maxLength={200} value={title} placeholder={file?.name ?? ""} onChange={(e) => setTitle(e.target.value)} aria-describedby="seal-title-hint" /></Field>
        <Field id="seal-note" label="Private note (optional)"><textarea id="seal-note" rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </section>

      <section className="card stack">
        <SwitchRow label="Keep the content with Agora" checked={keep} onChange={(e) => setKeep(e.target.checked)}
          hint={`Needed if someone else should be able to open it later. Stored encrypted with a key Agora holds, so it is not end-to-end encrypted. Up to ${sizeLabel(MAX_STORED_BYTES)}.`} />
        {!keep && <Choices legend="Who keeps the secret code?" name="seal-code" value={codeWith} onChange={setCodeWith} options={[
          { value: "agora", label: "Agora keeps it for me", hint: "Simplest. It is added to your proof file each time you download it." },
          { value: "me", label: "Only I keep it", hint: "You download it once, right after sealing. If you lose it, the seal can never be matched to a file." }]} />}
        <p className="small muted flush">Every seal is mixed with a secret code first. That way nobody can work out a short text or a known file from the seal by trying guesses.</p>
      </section>

      <section className="card stack">
        <Choices legend="Should others be able to open it later?" name="seal-rule" value={rule} onChange={(v) => { setRule(v); setError(null); }} options={[
          { value: "none", label: "No, only me" },
          { value: "date", label: "On a certain day" },
          { value: "people", label: "When certain people approve", hint: "For example both sides of a comparison." },
          { value: "quiet", label: "If I go quiet", hint: "You check in now and then. If you stop, the people you choose can open it." }]} />
        {(rule === "date" || rule === "people") && <Field id="seal-date" label={rule === "date" ? "Opens on" : "Not before (optional)"}>
          <input id="seal-date" type="date" min={today()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>}
        {rule === "people" && <PeoplePicker label="Who has to approve" value={approvers} onChange={setApprovers} hint="They are asked right away, and can open it once it is open." />}
        {rule === "people" && approvers.length > 1 && <Field id="seal-k" label="How many of them are enough" hint={`Leave empty for all ${approvers.length}.`}>
          <input id="seal-k" type="number" min={1} max={approvers.length} value={needed} onChange={(e) => setNeeded(e.target.value)} style={{ maxWidth: 120 }} aria-describedby="seal-k-hint" /></Field>}
        {rule === "quiet" && <Field id="seal-days" label="Days without a check-in" hint="14 to 3,650. You are warned a week before, and it opens at least 3 days after that warning.">
          <input id="seal-days" type="number" min={14} max={3650} required value={days} onChange={(e) => setDays(e.target.value)} style={{ maxWidth: 120 }} aria-describedby="seal-days-hint" /></Field>}
        {rule !== "none" && <PeoplePicker label={rule === "people" ? "Who else can open it (optional)" : "Who can open it"} value={recipients} onChange={setRecipients}
          exclude={approvers.map((p) => p.user_id)} hint="They are not told until it opens." />}
        {rule !== "none" && !keep && <Next>Without a copy at Agora, they get the proof but not the content. You would have to send them the content yourself.</Next>}
      </section>
      <ErrorLine text={error} />
      <div className={s.actions}><button className="btn btn-primary" disabled={busy}>{busy ? "Sealing…" : "Seal it"}</button>
        <span className="small muted">A seal shows that this content existed at this time. It is not a patent and not legal advice.</span></div>
    </form>
  );
}
