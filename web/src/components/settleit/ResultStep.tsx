"use client";
import { useState, type FormEvent } from "react";
import { settleit, type Dispute, type Slot } from "@/lib/api/settleit";
import { formatDay } from "@/lib/format";
import { sha256Hex } from "@/lib/browserCrypto";
import { ConfirmButton } from "@/components/Confirm";
import { nameOf, useAction } from "./parts";
import { outcomeTitle } from "./TestStep";

const STANDING = {
  waiting: "Waiting for both sides to answer.", acknowledged: "Both sides acknowledge this result.",
  contested: "This result is contested.", no_answer: "The time to answer has passed. Silence is not counted as agreement.",
};

export function RecordResult({ d, reload }: { d: Dispute; reload: () => void }) {
  const test = d.page!.agreed_test!;
  const [outcome, setOutcome] = useState("");
  const [notes, setNotes] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [asking, setAsking] = useState(false);
  const { run, busy, problem } = useAction(reload);
  async function send() {
    await run(async () => settleit.result(d.id, { outcome, observations: notes.trim(), evidence_url: url.trim(), data_sha256: file ? await sha256Hex(file) : null }));
    setAsking(false);
  }
  return (
    <form className="card stack" aria-label="Record the result" onSubmit={(e: FormEvent) => { e.preventDefault(); setAsking(true); }}>
      <h2>Record the result</h2>
      <fieldset className="field">
        <legend>Which agreed result happened?</legend>
        {Object.entries(test.outcomes).map(([k, v]) => (
          <label key={k} className="check">
            <input type="radio" name="si-outcome" checked={outcome === k} onChange={() => { setOutcome(k); setAsking(false); }} required />
            <span><strong>{outcomeTitle(d, k)}</strong>: {v}</span>
          </label>
        ))}
      </fieldset>
      <div className="field"><label htmlFor="si-notes">What you saw</label>
        <textarea id="si-notes" rows={4} maxLength={10000} value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
      <div className="field"><label htmlFor="si-url">Link to the data (optional)</label>
        <input id="si-url" type="url" maxLength={500} placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} /></div>
      <div className="field"><label htmlFor="si-file">Data file (optional)</label>
        <input id="si-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <span className="hint">The file stays on your device. Only its fingerprint is recorded, so the file can be checked later.</span></div>
      {problem}
      {asking ? (
        <div className="row" role="group" aria-label="Confirm the result">
          <span>Record this for good? It cannot be edited.</span>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void send()}>{busy ? "Recording…" : "Record it"}</button>
          <button type="button" className="btn btn-ghost" onClick={() => setAsking(false)}>Go back</button>
        </div>
      ) : <div><button type="submit" className="btn btn-primary" disabled={!outcome || !(notes.trim() || url.trim() || file)}>Record result</button></div>}
    </form>
  );
}

function Contest({ d, reload }: { d: Dispute; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const { run, busy, problem } = useAction(reload);
  if (!open) return <button type="button" className="btn" onClick={() => setOpen(true)}>Contest it</button>;
  return (
    <form className="stack" style={{ width: "100%" }} onSubmit={(e) => { e.preventDefault(); void run(() => settleit.answerResult(d.id, "contested", reason.trim())).then((ok) => ok && setOpen(false)); }}>
      <div className="field"><label htmlFor="si-why">Why do you contest it?</label>
        <textarea id="si-why" rows={3} required minLength={3} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></div>
      {problem}
      <div className="row"><button type="submit" className="btn btn-danger" disabled={busy || reason.trim().length < 3}>Record my objection</button>
        <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  );
}

export function ResultStep({ d, reload }: { d: Dispute; reload: () => void }) {
  const r = d.page!.result!;
  const [text, setText] = useState("");
  const { run, busy, problem } = useAction(reload);
  const has = (a: string) => d.actions.includes(a);
  return (
    <section className="card stack" aria-labelledby="si-result">
      <h2 id="si-result">Result</h2>
      <p><strong>{outcomeTitle(d, r.outcome)}</strong>: {r.outcome_means}</p>
      {r.observations && <p className="settle-pre">{r.observations}</p>}
      {r.evidence_url && <p><a href={r.evidence_url} target="_blank" rel="noopener noreferrer nofollow">Open the linked data</a> <span className="small muted settle-hash">({r.evidence_url})</span></p>}
      {r.data_sha256 && <details><summary>Fingerprint of the data file</summary><p className="small muted settle-hash">{r.data_sha256}</p></details>}
      <p className={r.standing === "contested" ? "alert alert-warning" : "notice"} role="status">
        {STANDING[r.standing]}{r.standing === "waiting" && r.answer_by ? ` Answer by ${formatDay(r.answer_by)}.` : ""}
      </p>
      <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
        {(["A", "B"] as Slot[]).map((s) => r.answers[s] && (
          <li key={s}>{nameOf(d, s)} {r.answers[s]!.verdict === "contested" ? "contested" : "acknowledged"} it{r.answers[s]!.reason ? `: ${r.answers[s]!.reason}` : "."}</li>
        ))}
      </ul>
      {problem}
      <div className="row">
        {has("acknowledge") && <button type="button" className="btn btn-primary" onClick={() => void run(() => settleit.answerResult(d.id, "acknowledged"))}>Acknowledge the result</button>}
        {has("contest") && <Contest d={d} reload={reload} />}
      </div>
      {d.page!.responses.map((x, i) => <blockquote key={i}><strong>{nameOf(d, x.party)}:</strong> {x.text}</blockquote>)}
      {has("respond") && (
        <form className="stack" aria-label="Your response" onSubmit={(e) => { e.preventDefault(); void run(() => settleit.respond(d.id, text.trim())); }}>
          <div className="field"><label htmlFor="si-resp">Add one short response (optional)</label>
            <textarea id="si-resp" rows={2} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
            <span className="hint">You get one, and it cannot be edited.</span></div>
          <div><button type="submit" className="btn" disabled={busy || !text.trim()}>Post response</button></div>
        </form>
      )}
      {d.page!.taken_down && <p className="notice" role="note">Agora staff took down the published record. You both still have it here, but it cannot be published again.</p>}
      {(has("publish") || has("unpublish")) && (
        <div className="stack">
          <h3>Publish this record</h3>
          <p className="small muted">It is shown to signed-in members only if you both agree, under pen names or as Party A and Party B. What you each wrote is shown as written, so check it for names. Any change to the record withdraws both agreements.</p>
          <p className="small">{d.publish_consent.length === 2 ? "Published." : d.publish_consent.length === 1 ? "One of you has agreed." : "Not published."}</p>
          <div className="row">
            {has("publish") && <ConfirmButton label="Agree to publish" danger={false} question="Let other members read this record?" yesLabel="Agree" onConfirm={async () => { await run(() => settleit.publish(d.id, true)); }} />}
            {has("unpublish") && <button type="button" className="btn" onClick={() => void run(() => settleit.publish(d.id, false))}>Take back my agreement</button>}
            {d.publish_consent.length === 2 && <a href={`/settle-it/records/${encodeURIComponent(d.id)}`}>View the published record</a>}
          </div>
        </div>
      )}
    </section>
  );
}
