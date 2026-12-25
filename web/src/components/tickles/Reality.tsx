"use client";
import { useState } from "react";
import { tickles, type Evidence, type Tickle } from "@/lib/api/tickles";
import { ConfirmButton } from "@/components/Confirm";
import { useAction } from "@/components/settleit/parts";
import { Report } from "./parts";

function EvidenceItem({ e, t, reload }: { e: Evidence; t: Tickle; reload: () => void }) {
  const { run, busy, problem } = useAction(reload);
  const canWeigh = t.is_member && !t.archived;
  return (
    <li className="stack">
      <a href={e.url} target="_blank" rel="noopener noreferrer nofollow">{e.title}</a>
      <span className="small muted settle-hash">{e.url}</span>
      {e.note && <p className="small settle-pre">{e.note}</p>}
      <div className="row">
        <span className="small muted">{e.holds} say it holds up · {e.weak} say it is weak</span>
        {canWeigh && (["holds", "weak"] as const).map((v) => (
          <button key={v} type="button" className={e.my_verdict === v ? "btn btn-sm btn-primary" : "btn btn-sm"} aria-pressed={e.my_verdict === v}
            disabled={busy} onClick={() => void run(() => tickles.weigh(e.id, v))}>{v === "holds" ? "Holds up" : "Weak"}</button>
        ))}
      </div>
      <div className="row fx-quiet">
        {t.can_moderate && <ConfirmButton label="Remove" question="Remove this link?" yesLabel="Remove" onConfirm={async () => { await run(() => tickles.dropEvidence(e.id)); }} />}
        <Report target="evidence" id={e.id} what={`the link ${e.title}`} />
      </div>
      {problem}
    </li>
  );
}

export function Reality({ t, reload }: { t: Tickle; reload: () => void }) {
  const [score, setScore] = useState(t.my_rating ?? 50);
  const [form, setForm] = useState({ url: "", title: "", note: "", direction: "toward" as "toward" | "against" });
  const rate = useAction(reload);
  const add = useAction(() => { setForm({ url: "", title: "", note: "", direction: "toward" }); reload(); });
  const m = t.reality_meter;
  const canAct = t.is_member && !t.archived;
  return (
    <section className="card stack" aria-labelledby="rm-h">
      <h2 id="rm-h">Reality meter</h2>
      <p>{m && m.count ? `Members put it at ${m.median} out of 100 (${m.count} rating${m.count === 1 ? "" : "s"}).` : "No ratings yet."}</p>
      {canAct && (
        <div className="stack">
          <label htmlFor="rm-score">How close to real is this? ({score} of 100)</label>
          <input id="rm-score" type="range" min={0} max={100} value={score} onChange={(e) => setScore(Number(e.target.value))} />
          <div><button className="btn btn-sm" type="button" disabled={rate.busy} onClick={() => void rate.run(() => tickles.rate(t.id, score))}>{t.my_rating == null ? "Submit my rating" : "Change my rating"}</button></div>
          {rate.problem}
        </div>
      )}
      {(["toward", "against"] as const).map((dir) => {
        const items = (t.evidence ?? []).filter((e) => e.direction === dir);
        return (
          <div key={dir} className="stack">
            <h3>{dir === "toward" ? "Points towards it becoming real" : "Points against"}</h3>
            {items.length ? <ul className="stack" style={{ listStyle: "none", padding: 0 }}>{items.map((e) => <EvidenceItem key={e.id} e={e} t={t} reload={reload} />)}</ul>
              : <p className="small muted">No links yet.</p>}
          </div>
        );
      })}
      {canAct && (
        <details>
          <summary>Cite a link</summary>
          <form className="stack" aria-label="Cite a link" onSubmit={(e) => { e.preventDefault(); void add.run(() => tickles.addEvidence(t.id, form)); }}>
            <div className="field"><label htmlFor="ev-url">Web address</label><input id="ev-url" type="url" required maxLength={500} placeholder="https://" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} /></div>
            <div className="field"><label htmlFor="ev-title">What it shows</label><input id="ev-title" required minLength={3} maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
            <div className="field"><label htmlFor="ev-note">Note (optional)</label><textarea id="ev-note" rows={2} maxLength={1000} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></div>
            <div className="field"><span aria-hidden="true" className="fx-label">Which way it points</span>
            <div role="radiogroup" aria-label="Which way it points" className="row">
              {(["toward", "against"] as const).map((v) => (
                <label key={v} className="check"><input type="radio" name="ev-dir" checked={form.direction === v} onChange={() => setForm({ ...form, direction: v })} /> {v === "toward" ? "Towards" : "Against"}</label>
              ))}
            </div></div>
            {add.problem}
            <div><button type="submit" className="btn btn-sm btn-primary" disabled={add.busy}>Add link</button></div>
          </form>
        </details>
      )}
    </section>
  );
}
