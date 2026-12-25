"use client";
import { useId, useState, type FormEvent } from "react";
import { ftlabs, type DataSource, type Engagement, type LabOptions } from "@/lib/api/ftlabs";
import { sha256Hex } from "@/lib/browserCrypto";
import { formatDay } from "@/lib/format";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { CardTitle, Select } from "@/components/kit";
import { LICENCE, NEEDS_LICENCE_NOTE, SOURCE_STATUS, size } from "./labels";
import { ActError, useAct, type Act } from "./useAct";
import s from "./ftlabs.module.css";

/** Largest file sent from this page; the lab places larger ones on the training computer. */
export const MAX_UPLOAD = 1_000_000;

function SourceForm({ e, options, onDone, onCancel }: { e: Engagement; options: LabOptions; onDone: () => void; onCancel: () => void }) {
  const id = useId();
  const act = useAct();
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [people, setPeople] = useState("");
  const [licence, setLicence] = useState("own-work");
  const [licenceNote, setLicenceNote] = useState("");
  const [consent, setConsent] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const uploads = options.upload_available && e.training_location === "agora_managed";
  const needsNote = NEEDS_LICENCE_NOTE.includes(licence);

  async function save(ev: FormEvent) {
    ev.preventDefault();
    const p = !name.trim() ? "Give the data a name." : !people ? "Say whether the data is about people." : needsNote && !licenceNote.trim() ? "Say in a sentence what the licence allows."
      : !consent.trim() ? "Say who gave permission to train on this data." : null;
    setProblem(p);
    if (p) return;
    await act.run(async () => {
      const sha = file ? await sha256Hex(file) : null;
      const made = await ftlabs.addSource(e.id, {
        descriptor: { name: name.trim(), contains_personal_data: people, ...(about.trim() ? { notes: about.trim() } : {}), ...(file ? { size: size(file.size), format: "Plain text" } : {}) },
        licence, licence_note: needsNote ? licenceNote.trim() : "", consent_basis: consent.trim(), sha256: sha });
      // The registration stands even if sending the file fails: it can be sent again from the list.
      if (file && uploads && file.size <= MAX_UPLOAD) {
        try { await ftlabs.sendFile(e.id, made.id, file); } catch { /* the list shows "file missing" with its own button */ }
      }
      onDone();
    }, "Data registered");
  }
  return (
    <form className="stack" onSubmit={save} noValidate aria-label="Register data">
      <div className="field"><label htmlFor={`${id}-n`}>Name</label><input id={`${id}-n`} type="text" maxLength={200} value={name} onChange={(x) => setName(x.target.value)} placeholder="Field notes 2024" /></div>
      <div className="field"><label htmlFor={`${id}-a`}>What is in it? (optional)</label>
        <textarea id={`${id}-a`} rows={2} maxLength={500} value={about} onChange={(x) => setAbout(x.target.value)} aria-describedby={`${id}-ah`} />
        <p id={`${id}-ah`} className="hint">Describe it only. Do not paste the data here.</p></div>
      <div className="field"><label htmlFor={`${id}-p`}>Is any of it about people?</label>
        <Select id={`${id}-p`} value={people} onChange={setPeople} options={[{ value: "", label: "Choose…" }, { value: "no", label: "No" }, { value: "yes, anonymous", label: "Yes, with names and details removed" }, { value: "yes", label: "Yes, people can be recognised" }]} /></div>
      {people === "yes" && <p className="notice" role="note">A model can repeat what it learned. Remove names and details first, unless everyone in the data agreed to this use.</p>}
      <div className="field"><label htmlFor={`${id}-l`}>Licence</label>
        <Select id={`${id}-l`} value={licence} onChange={setLicence} options={options.licences.map((l) => ({ value: l, label: LICENCE[l] ?? l }))} /></div>
      {needsNote && <div className="field"><label htmlFor={`${id}-ln`}>What does the licence allow?</label><input id={`${id}-ln`} type="text" maxLength={1000} value={licenceNote} onChange={(x) => setLicenceNote(x.target.value)} /></div>}
      <div className="field"><label htmlFor={`${id}-c`}>Who gave permission to train on it, and how?</label>
        <textarea id={`${id}-c`} rows={2} maxLength={500} value={consent} onChange={(x) => setConsent(x.target.value)} placeholder="We wrote these notes ourselves and all agreed." /></div>
      <div className="field">
        <label htmlFor={`${id}-f`}>The file (optional)</label>
        <input id={`${id}-f`} type="file" accept=".txt,.csv,.jsonl,.md,text/plain" onChange={(x) => setFile(x.target.files?.[0] ?? null)} aria-describedby={`${id}-fh`} />
        <p id={`${id}-fh`} className="hint">Plain text, one example per line. {uploads
          ? file && file.size > MAX_UPLOAD ? `This file is ${size(file.size)}, too large to send from here. Its fingerprint is registered; give the file to the lab team, who place it on the training computer.`
            : "Its fingerprint is made here, then the file goes to the training computer and nowhere else."
          : "The file stays with you. Only its fingerprint is made here and registered, so everyone knows which data was meant."}</p>
      </div>
      {problem && <p role="alert" className="alert alert-error">{problem}</p>}
      <ActError act={act} />
      <div className="row">
        <button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : "Register"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function SendFile({ e, d, act }: { e: Engagement; d: DataSource; act: Act }) {
  const id = useId();
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="field">
      <label htmlFor={id}>Send the file of {d.descriptor.name}</label>
      <input id={id} type="file" accept=".txt,.csv,.jsonl,.md,text/plain" disabled={act.busy} onChange={(x) => {
        const f = x.target.files?.[0];
        if (!f) return;
        setErr(f.size > MAX_UPLOAD ? `This file is ${size(f.size)}, too large to send from here. Give it to the lab team.` : null);
        if (f.size <= MAX_UPLOAD) void act.run(() => ftlabs.sendFile(e.id, d.id, f), "File sent");
      }} />
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </div>
  );
}

const ABOUT_PEOPLE: Record<string, string> = { no: "Not about people", "yes, anonymous": "About people, names removed", yes: "About people who can be recognised" };

/** What the model learns from: registered with its licence and permission; the permission can be withdrawn. */
export function SourcesPanel({ e, options, reload }: { e: Engagement; options: LabOptions; reload: () => void }) {
  const [adding, setAdding] = useState(false);
  const act = useAct(reload);
  const can = e.you_can;
  const canSend = can.add_data && options.upload_available && e.training_location === "agora_managed";
  if (!e.sources.length && !can.add_data) return null;
  return (
    <section className="card stack" aria-label="Data">
      <CardTitle as="h2">Data</CardTitle>
      {e.sources.length === 0 && !adding && <p className="muted flush">Register what the model should learn from, and who allowed it.</p>}
      <ActError act={act} />
      {e.sources.length > 0 && (
        <ul className={s.list} aria-label="Data sources">
          {e.sources.map((d) => (
            <li key={d.id}>
              <div className={s.row}><strong>{d.descriptor.name}</strong><span className="tag">{SOURCE_STATUS[d.status]}</span></div>
              <p className="small muted flush">{[LICENCE[d.licence] ?? "Other licence", d.descriptor.records && `${d.descriptor.records} examples`, ABOUT_PEOPLE[d.descriptor.contains_personal_data ?? ""]].filter(Boolean).join(" · ")}</p>
              {d.descriptor.notes && <p className={`small ${s.text}`}>{d.descriptor.notes}</p>}
              {d.licence_note && <p className={`small ${s.text}`}>Licence: {d.licence_note}</p>}
              <p className={`small ${s.text}`}>Permission: {d.consent.basis} <span className="muted">({d.consent.by}{d.consent.at ? `, ${formatDay(d.consent.at)}` : ""})</span></p>
              {d.status === "active" && d.file_ready === false && <p className="small flush">The file is not on the training computer yet.</p>}
              {d.status === "active" && d.file_ready === false && canSend && <SendFile e={e} d={d} act={act} />}
              {d.status !== "withdrawn" && (
                <div className="row">
                  {d.status === "needs_confirm" && can.add_data && <AskButton label="Confirm the permission" prompt="Who gave permission to train on it, and how?" submitLabel="Confirm" required
                    onSubmit={async (text) => { await act.run(() => ftlabs.confirmSource(e.id, d.id, text), "Permission confirmed"); }} />}
                  {(d.mine || can.is_group_admin) && <ConfirmButton label="Withdraw permission" yesLabel="Withdraw"
                    question={e.status === "handed_over" ? "The group already has the model. It will be told to stop using it." : "Training on it stops, and the file and models made from it are removed."}
                    onConfirm={async () => { await act.run(() => ftlabs.withdraw(d.id), "Permission withdrawn"); }} />}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {adding ? <SourceForm e={e} options={options} onDone={() => { setAdding(false); reload(); }} onCancel={() => setAdding(false)} />
        : can.add_data && <div><button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>Register data</button></div>}
    </section>
  );
}
