"use client";
import { useEffect, useState } from "react";
import { publishing, type Version } from "@/lib/api/publishing";
import { download } from "@/lib/browserCrypto";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, timeAgo } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, SegmentedControl, Skeleton } from "@/components/kit";
import { Reader } from "./Reader";
import type { PanelProps } from "./Workspace";
import { CopyHash, Doi, Problem, useAct } from "./parts";

const words = (t: string) => t.split(/\s+/).filter(Boolean).length;
const draftKey = (id: string, base: number) => `agora.ms.${id}.${base}`;
const keep = {  // unsaved text survives a reload or a wrong tap, in this tab only
  get: (k: string) => { try { return sessionStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string | null) => { try { if (v === null) sessionStorage.removeItem(k); else sessionStorage.setItem(k, v); } catch { /* full or blocked */ } },
};

/** Writing: the newest text, a preview, and "save as a new version". In a reviewed paper this starts the next round. */
function Editor({ m, onChange, start, base }: PanelProps & { start: string; base: number }) {
  const { busy, error, run } = useAct();
  const key = draftKey(m.id, base);
  const [text, setText] = useState(() => keep.get(key) ?? start);
  const [restored, setRestored] = useState(() => (keep.get(key) ?? start) !== start);
  const [note, setNote] = useState("");
  const [mode, setMode] = useState("write");
  const dirty = text !== start;
  const revision = m.can.includes("revise") && !m.can.includes("add_version");
  useEffect(() => {
    keep.set(key, dirty ? text : null);
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, text, key]);
  const save = () => run(async () => {
    if (revision) { const next = await publishing.revise(m.id, text, note.trim()); keep.set(key, null); onChange(next); } else { await publishing.addVersion(m.id, text, note.trim()); keep.set(key, null); onChange(); }
  }, revision ? "The next review round has started" : "Saved as a new version");
  return (
    <section className="card stack" aria-label={revision ? "Write the revision" : "Write"}>
      <div className="spread">
        <SectionHeading glyph="write">{revision ? `Revision for round ${m.round + 1}` : "Write"}</SectionHeading>
        <SegmentedControl label="View" value={mode} onChange={setMode} options={[{ value: "write", label: "Write" }, { value: "read", label: "Read" }]} />
      </div>
      {restored && <p className="notice" role="status">Your unsaved text from earlier is back. <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setText(start); setRestored(false); }}>Use the saved version instead</button></p>}
      {mode === "read" ? <Reader content={text} format={m.format} label="Preview" /> : (
        <div className="field"><label htmlFor="pub-text">{m.format === "latex" ? "LaTeX source" : "Text"}</label>
          <textarea id="pub-text" className="pub-editor" value={text} spellCheck onChange={(e) => setText(e.target.value)} />
          <p className="hint">{formatNumber(words(text))} words{dirty ? " · not saved yet" : ""}</p></div>
      )}
      <div className="field"><label htmlFor="pub-note">What changed (optional)</label><input id="pub-note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} /></div>
      {m.status === "ready" && dirty && <p className="notice" role="note">Saving a new version asks every author to confirm again{m.deposits.some((d) => d.status === "package_prepared") ? ", and files prepared for another archive have to be prepared again" : ""}.</p>}
      <Problem text={error} />
      <div className="row">
        {revision ? <ConfirmButton label="Start the next round" danger={false} className="btn-primary" disabled={busy || !dirty || !text.trim()} yesLabel="Start round" question={`Start round ${m.round + 1} with this text? Earlier reviewers are asked to look again, and the authors have to confirm the new version before it is posted.`} onConfirm={async () => { await save(); }} />
          : <button type="button" className="btn btn-primary" disabled={busy || !dirty || !text.trim()} onClick={save}>{busy ? "Saving…" : "Save as a new version"}</button>}
      </div>
    </section>
  );
}

function Changes({ id, from, to }: { id: string; from: number; to: number }) {
  const d = useApi(() => publishing.diff(id, from, to), [id, from, to]);
  return (
    <Async state={d}>
      {(x) => x.too_long ? <p className="muted">These versions are too long to compare here. Download both instead.</p> : !x.lines.length ? <p className="muted">No difference in the text.</p> : (
        <div className="stack">
          <p className="small muted" role="status">{x.added} {x.added === 1 ? "line" : "lines"} added, {x.removed} removed</p>
          <ol className="pub-diff" aria-label={`Changes from version ${from} to ${to}`}>
            {x.lines.map((l, i) => l.op === "skip" ? <li key={i} data-op="skip"><span aria-hidden="true">…</span><span>unchanged lines</span></li>
              : <li key={i} data-op={l.op}><span aria-hidden="true">{l.op === "add" ? "+" : l.op === "del" ? "−" : ""}</span><span>{l.op !== "same" && <span className="sr-only">{l.op === "add" ? "Added: " : "Removed: "}</span>}{l.text}</span></li>)}
          </ol>
        </div>
      )}
    </Async>
  );
}

function VersionRow({ m, v, open, setOpen }: { m: PanelProps["m"]; v: Version; open: string; setOpen: (k: string) => void }) {
  const { busy, error, run } = useAct();
  const read = `read-${v.number}`, changes = `diff-${v.number}`;
  const text = useApi(() => (open === read ? publishing.version(m.id, v.number) : Promise.resolve(null)), [open === read, m.id, v.number]);
  return (
    <li>
      <div className="pub-row-main">
        <strong>Version {v.number}{v.number === m.versions.length ? " (newest)" : ""}</strong>
        {v.note && <p>{v.note}</p>}
        <p className="small muted">{v.created_by_name}, {timeAgo(v.created_at)} · {formatNumber(v.words)} words{v.doi && <> · posted: <Doi doi={v.doi} isTest={v.is_test} /></>}</p>
        <details className="small muted"><summary>Fingerprint</summary><p>Proves this exact text existed unchanged (SHA-256): <CopyHash value={v.sha256} label={`fingerprint of version ${v.number}`} /></p></details>
      </div>
      <div className="row">
        <button type="button" className="btn btn-sm" aria-expanded={open === read} onClick={() => setOpen(open === read ? "" : read)}>Read<span className="sr-only"> version {v.number}</span></button>
        {v.number > 1 && <button type="button" className="btn btn-sm" aria-expanded={open === changes} onClick={() => setOpen(open === changes ? "" : changes)}>What changed<span className="sr-only"> in version {v.number}</span></button>}
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => run(async () => { const f = await publishing.download(m.id, v.number, m.format); download(f.blob, f.name); })}>Download<span className="sr-only"> version {v.number}</span></button>
      </div>
      <Problem text={error} />
      {open === read && <div style={{ flexBasis: "100%" }}>{text.data ? <Reader content={text.data.content} format={m.format} label={`Version ${v.number}`} /> : text.error ? <Problem text={text.error} /> : <Skeleton variant="line" count={4} />}</div>}
      {open === changes && <div style={{ flexBasis: "100%" }}><Changes id={m.id} from={v.number - 1} to={v.number} /></div>}
    </li>
  );
}

export function TextPanel(p: PanelProps) {
  const { m } = p;
  const n = m.versions.length;
  const [open, setOpen] = useState("");
  const latest = useApi(() => (n ? publishing.version(m.id, n) : Promise.resolve(null)), [m.id, n]);
  const writing = m.can.includes("add_version") || m.can.includes("revise");
  return (
    <div className="stack">
      <Async state={latest}>
        {(v) => writing ? <Editor {...p} key={`${m.id}-${n}-${m.can.includes("revise")}`} base={n} start={v?.content ?? ""} />
          : <section className="card" aria-label="Current text"><Reader content={v?.content ?? ""} format={m.format} label={`Version ${n}`} /></section>}
      </Async>
      {n > 0 && (
        <section className="card stack" aria-label="Versions">
          <SectionHeading glyph="bequeath">Versions</SectionHeading>
          <ul className="pub-rows">{[...m.versions].reverse().map((v) => <VersionRow key={v.id} m={m} v={v} open={open} setOpen={setOpen} />)}</ul>
        </section>
      )}
    </div>
  );
}
