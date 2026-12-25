"use client";
import { useState, type FormEvent } from "react";
import { publishing, type Deposit, type Target } from "@/lib/api/publishing";
import { download } from "@/lib/browserCrypto";
import { ConfirmButton } from "@/components/Confirm";
import type { PanelProps } from "./Workspace";
import { Problem, sentence, useAct } from "./parts";
import { TARGETS } from "./words";

/** Choose where to post the newest version. Posting is public and final, so the last step asks again. */
export function PostForm({ m, onChange }: PanelProps) {
  const { busy, error, run } = useAct();
  const latest = m.versions.at(-1)!;
  const prepared = m.deposits.filter((d) => d.status === "package_prepared" && d.version_id === latest.id).map((d) => d.target);
  const targets = TARGETS.filter((t) => (t.id !== "zenodo" || m.zenodo_ready) && !prepared.includes(t.id));
  const [picked, setTarget] = useState<Target | null>(null);
  const [feed, setFeed] = useState(true);
  const chosen = targets.find((t) => t.id === picked) ?? targets[0];
  const target = chosen?.id ?? "zenodo";
  const own = target !== "zenodo";
  const send = () => run(async () => { await publishing.post(m.id, target, latest.id, feed); onChange(); });
  if (!chosen) return null;
  return (
    <form className="stack" aria-label="Post in public" onSubmit={(e) => e.preventDefault()}>
      <fieldset className="pub-choices">
        <legend className="pub-label">{prepared.length ? "Or somewhere else instead" : `Where to post version ${latest.number}`}</legend>
        {targets.map((t) => (
          <label key={t.id} className="pub-choice"><input type="radio" name="target" checked={target === t.id} onChange={() => setTarget(t.id)} /><span><strong>{t.name}</strong><span>{t.text}</span></span></label>
        ))}
      </fieldset>
      {!m.zenodo_ready && <p className="hint">Posting straight from Agora is not connected on this server yet, so you upload the prepared files yourself.</p>}
      {!own && <label className="check"><input type="checkbox" checked={feed} onChange={(e) => setFeed(e.target.checked)} /> Also tell my followers in the feed</label>}
      <Problem text={error} />
      <div className="row">
        {own ? <button type="button" className="btn btn-primary" disabled={busy} onClick={send}>Prepare the files for {chosen.name}</button>
          : <ConfirmButton label="Post it in public" danger={false} className="btn-primary" question={`Post version ${latest.number} on ${chosen.name}? Anyone can read it from then on. A posted paper can be marked as withdrawn, but never removed.`} yesLabel="Yes, post it" onConfirm={async () => { await send(); }} />}
      </div>
    </form>
  );
}

function Prepared({ d, ...p }: PanelProps & { d: Deposit }) {
  const { m, onChange } = p;
  const { busy, error, run } = useAct();
  const [identifier, setIdentifier] = useState("");
  const [feed, setFeed] = useState(true);
  const n = m.versions.find((v) => v.id === d.version_id)?.number ?? m.versions.length;
  const report = (e: FormEvent) => { e.preventDefault(); void run(async () => { await publishing.reportPosted(m.id, d.id, identifier.trim(), feed); onChange(); }, "Marked as posted"); };
  if (!d.package) return null;
  return (
    <section className="stack" aria-label={`Files for ${d.target_name}`}>
      <h3 className="pub-h">Post it on {d.target_name}</h3>
      <ol>{d.package.checklist.map((c) => <li key={c}>{c}</li>)}</ol>
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={() => run(async () => { const f = await publishing.download(m.id, n, m.format); download(f.blob, f.name); })}>Download the text</button>
        <button type="button" className="btn btn-sm" onClick={() => download(new Blob([JSON.stringify(d.package!.metadata, null, 2)], { type: "application/json" }), "details.json")}>Download the details</button>
      </div>
      <form className="stack" onSubmit={report} aria-label={`Report the ${d.target_name} identifier`}>
        <div className="field"><label htmlFor={`ident-${d.id}`}>{d.target_name} identifier</label>
          <input id={`ident-${d.id}`} value={identifier} required maxLength={200} autoComplete="off" onChange={(e) => setIdentifier(e.target.value)} />
          <p className="hint">{d.target === "arxiv" ? "For example 2701.01234, from the confirmation arXiv sends you." : `The DOI ${d.target_name} gave your paper. It starts with 10.`} Agora checks its form, not whether the paper is there.</p></div>
        <label className="check"><input type="checkbox" checked={feed} onChange={(e) => setFeed(e.target.checked)} /> Also tell my followers in the feed</label>
        <Problem text={error} />
        <div className="row"><button className="btn btn-primary" disabled={busy || !identifier.trim()}>It is posted</button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => run(async () => { await publishing.cancelDeposit(m.id, d.id); onChange(); })}>Do not post there</button></div>
      </form>
    </section>
  );
}

/** Deposits that still need somebody: files prepared for another archive, or a failed one. */
export function Deposits(p: PanelProps) {
  const { m, onChange } = p;
  const { busy, error, run } = useAct();
  const failed = m.deposits.find((d) => d.status === "failed" && d.version_id === m.versions.at(-1)?.id);
  if (!m.me.author) return null;
  return (
    <>
      {m.deposits.filter((d) => d.status === "package_prepared").map((d) => <Prepared key={d.id} d={d} {...p} />)}
      {failed && !m.deposits.some((d) => d.status === "sending") && (
        <div className="stack" role="group" aria-label="Posting failed">
          <Problem text={error ?? `Posting to ${failed.target_name} did not work: ${sentence(failed.error || "the archive did not answer")}`} />
          <p className="small muted">Nothing is posted twice: trying again goes on where it stopped.</p>
          <div className="row">
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => run(async () => { await publishing.post(m.id, failed.target, failed.version_id, true); onChange(); })}>Try again</button>
            <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => run(async () => { await publishing.cancelDeposit(m.id, failed.id); onChange(); })}>Give up on this attempt</button>
          </div>
        </div>
      )}
    </>
  );
}
