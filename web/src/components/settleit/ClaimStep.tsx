"use client";
import { useState, type FormEvent } from "react";
import { settleit, type ClaimIn, type Dispute, type SettleClaim, type Slot } from "@/lib/api/settleit";
import { nameOf, useAction } from "./parts";

const FIELDS: { key: keyof ClaimIn; label: string; theirs: string; hint: string }[] = [
  { key: "claim", label: "What I claim", theirs: "Claim", hint: "One or two sentences." },
  { key: "prediction", label: "What I predict the test will show", theirs: "Prediction", hint: "Be concrete: a number, a direction, a yes or no." },
  { key: "would_change_mind", label: "What would change my mind", theirs: "What would change their mind", hint: "The result you would accept as showing you were wrong." },
];

function ClaimText({ c, mine = false }: { c: SettleClaim; mine?: boolean }) {
  return (
    <dl className="settle-claim">
      {FIELDS.map((f) => (
        <div key={f.key}><dt className="small muted">{mine ? f.label : f.theirs}</dt><dd>{c[f.key]}</dd></div>
      ))}
    </dl>
  );
}

function MyClaim({ d, mine, reload }: { d: Dispute; mine: SettleClaim; reload: () => void }) {
  const editable = d.actions.includes("write_claim");
  const [v, setV] = useState<ClaimIn>({ claim: mine.claim, prediction: mine.prediction, would_change_mind: mine.would_change_mind });
  const { run, busy, problem } = useAction(reload);
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState(false);
  const signed = (d.page?.proposed_test?.signed_by.length ?? 0) > 0;
  const changed = FIELDS.some((f) => v[f.key].trim() !== mine[f.key]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaved(await run(() => settleit.claim(d.id, v)));
  }
  if (!editable) return <ClaimText c={mine} mine={d.you !== "runner"} />;
  if (mine.submitted && !editing) {
    return (
      <>
        <ClaimText c={mine} mine />
        <div><button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Change my claim</button></div>
      </>
    );
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Your claim">
      {FIELDS.map((f) => (
        <div className="field" key={f.key}>
          <label htmlFor={`si-${f.key}`}>{f.label}</label>
          <textarea id={`si-${f.key}`} rows={2} maxLength={3000} required value={v[f.key]} aria-describedby={`si-${f.key}-h`}
            onChange={(e) => { setSaved(false); setV({ ...v, [f.key]: e.target.value }); }} />
          <span id={`si-${f.key}-h`} className="hint">{f.hint}</span>
        </div>
      ))}
      {signed && changed && <p className="alert alert-warning" role="status">Saving a change clears the signatures on the proposed test.</p>}
      {problem}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy || !changed || FIELDS.some((f) => !v[f.key].trim())}>{busy ? "Saving…" : mine.submitted ? "Save changes" : "Submit my claim"}</button>
        {editing && <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)}>Cancel</button>}
        {saved && <span role="status" className="small muted">Saved.</span>}
      </div>
    </form>
  );
}

export function Claims({ d, reload }: { d: Dispute; reload: () => void }) {
  const claims = d.page!.claims_and_predictions;
  const mine: Slot = d.you === "B" ? "B" : "A";
  const order: Slot[] = d.you === "runner" ? ["A", "B"] : [mine, mine === "A" ? "B" : "A"];
  return (
    <section className="card stack" aria-labelledby="si-claims">
      <h2 id="si-claims">Claims and predictions</h2>
      {d.status === "negotiating" && (claims.A.hidden || claims.B.hidden) && (
        <p className="notice">Each claim stays hidden until you have both submitted, so neither of you can copy the other.</p>
      )}
      {order.map((s) => (
        <div key={s} className="stack">
          <h3>{nameOf(d, s)} {claims[s].revised && <span className="tag">Edited after both were shown</span>}</h3>
          {s === d.you ? <MyClaim key={claims[s].claim + claims[s].prediction} d={d} mine={claims[s]} reload={reload} />
            : claims[s].hidden ? <p className="muted">{claims[s].submitted ? "Submitted. You will see it once you submit yours." : "Not submitted yet."}</p>
              : claims[s].submitted ? <ClaimText c={claims[s]} /> : <p className="muted">Not submitted.</p>}
        </div>
      ))}
    </section>
  );
}
