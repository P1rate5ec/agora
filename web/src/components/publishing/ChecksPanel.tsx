"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { publishing, type Badge } from "@/lib/api/publishing";
import { sha256Hex } from "@/lib/browserCrypto";
import { isEnabled } from "@/lib/release";
import { useFeatures } from "@/lib/useFeatures";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { SectionHeading, SegmentedControl, Select } from "@/components/kit";
import { CheckReport } from "./CheckReport";
import type { PanelProps } from "./Workspace";
import { Problem, useAct } from "./parts";
import { BADGE } from "./words";

const OPEN_LICENSES = new Set(["CC-BY-4.0", "CC0-1.0", "MIT", "Apache-2.0"]);  // the ones the badge accepts

/** Claim "open data" or "open code": pick one of your own public registry records, or, without the registry, give the
 * address and the file itself (only its fingerprint is sent). */
function Claim({ m, done }: { m: PanelProps["m"]; done: () => void }) {
  const { busy, error, run, setError } = useAct();
  const registry = isEnabled(useFeatures().data, "ipregistry");
  const [kind, setKind] = useState<"open_data" | "open_code">("open_data");
  const [record, setRecord] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const mine = useApi(() => (registry ? publishing.registryRecords() : Promise.resolve([])), [registry]);
  const want = kind === "open_data" ? "dataset" : "code";
  const rows = (mine.data ?? []).filter((r) => r.kind === want && r.visibility === "public");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!registry && !file) { setError("Choose the file you shared, so its fingerprint can be recorded."); return; }
    void run(async () => {
      await publishing.claimBadge(m.id, { kind, url: url.trim(), ...(registry ? { ip_record_id: record } : { sha256: await sha256Hex(file!) }) });
      done();
    }, "Badge added");
  };
  return (
    <form className="stack" onSubmit={submit} aria-label="Add a badge">
      <SegmentedControl label="What is open" value={kind} onChange={(v) => { setKind(v as typeof kind); setRecord(""); }} options={[{ value: "open_data", label: "Open data" }, { value: "open_code", label: "Open code" }]} />
      {registry ? (
        <div className="field"><label htmlFor="c-rec">Registry record</label>
          <Select id="c-rec" value={record} onChange={setRecord} options={[{ value: "", label: mine.loading ? "Loading…" : rows.length ? "Choose a record" : `You have no public ${want} record`, disabled: true }, ...rows.map((r) => ({ value: r.id, label: `${r.title} (${r.license_name ?? r.license})`, disabled: !OPEN_LICENSES.has(r.license) }))]} />
          <p className="hint">The record must be public and openly licensed. <Link href="/ip-registry">Open the registry</Link></p></div>
      ) : (
        <div className="field"><label htmlFor="c-file">The shared file</label><input id="c-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /><p className="hint">The file stays on your device; only its fingerprint is sent.</p></div>
      )}
      <div className="field"><label htmlFor="c-url">Where anyone can get it</label><input id="c-url" type="url" value={url} placeholder="https://" required onChange={(e) => setUrl(e.target.value)} /></div>
      <Problem text={error ?? mine.error} />
      <div><button className="btn btn-sm btn-primary" disabled={busy || !url.trim() || (registry && !record)}>Add the badge</button></div>
    </form>
  );
}

function BadgeRow({ b }: { b: Badge }) {
  const url = typeof b.evidence.url === "string" && /^https?:\/\//.test(b.evidence.url) ? b.evidence.url : null;
  return (
    <li><div className="pub-row-main"><strong>{BADGE[b.kind].label}</strong><p>{BADGE[b.kind].text}{b.evidence.registry_checked === false ? " Not checked against the registry." : ""}</p>
      <p className="small muted">Since {formatDay(b.at)}{url && <> · <a href={url} target="_blank" rel="noreferrer nofollow">Open it</a></>}</p></div></li>
  );
}

function Figures({ m, reload }: { m: PanelProps["m"]; reload: () => void }) {
  const { busy, error, run } = useAct();
  const list = useApi(() => publishing.figures(m.id), [m.id]);
  const can = m.can.includes("figures") && m.me.member;
  const again = () => { list.reload(); reload(); };
  return (
    <section className="card stack" aria-label="Figures">
      <SectionHeading>Figures</SectionHeading>
      <p className="muted">Add the figures of the paper to check whether one was used twice. The pictures are not kept, only a fingerprint of each.</p>
      <Async state={list} skeleton="row">
        {(rows) => rows.length ? <ul className="pub-rows">{rows.map((f) => <li key={f.id}><span className="pub-row-main">{f.filename}</span>{can && <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => run(async () => { await publishing.removeFigure(m.id, f.id); again(); })}>Remove<span className="sr-only"> {f.filename}</span></button>}</li>)}</ul> : <p className="muted">No figures yet.</p>}
      </Async>
      {can && <div className="field"><label htmlFor="c-fig">Add a figure</label><input id="c-fig" type="file" accept="image/png,image/jpeg,image/webp,image/gif,image/tiff" disabled={busy}
        onChange={(e) => { const f = e.target.files?.[0]; const el = e.target; if (f) void run(async () => { await publishing.addFigure(m.id, f); again(); }, "Figure added").finally(() => { el.value = ""; }); }} /></div>}
      <Problem text={error} />
    </section>
  );
}

export function ChecksPanel({ m }: PanelProps) {
  const n = m.versions.length;
  const report = useApi(() => (n ? publishing.integrity(m.id) : Promise.resolve(null)), [m.id, n]);
  const badges = useApi(() => (m.doi ? publishing.badges(m.id) : Promise.resolve([])), [m.id, m.doi]);
  const [claiming, setClaiming] = useState(false);
  return (
    <div className="stack">
      <section className="card stack" aria-label="Automatic checks">
        <SectionHeading glyph="verify">Automatic checks</SectionHeading>
        <p className="muted">Hints for you to look at before others do. They are not a verdict.</p>
        {!n ? <EmptyState compact k="verify" title="Nothing to check yet" text="Save a first version of the text." /> : <Async state={report}>{(r) => (r ? <CheckReport report={r} /> : null)}</Async>}
      </section>
      <Figures m={m} reload={report.reload} />
      {m.doi && (
        <section className="card stack" aria-label="Badges">
          <SectionHeading glyph="honor" action={m.can.includes("claim_badge") && !claiming ? <button type="button" className="btn btn-sm" onClick={() => setClaiming(true)}>Add a badge</button> : undefined}>Badges</SectionHeading>
          <Async state={badges} skeleton="row">{(rows) => (rows.length ? <ul className="pub-rows">{rows.map((b) => <BadgeRow key={b.kind} b={b} />)}</ul> : <p className="muted">No badges yet. &ldquo;Peer reviewed&rdquo; and &ldquo;Replicated&rdquo; appear by themselves.</p>)}</Async>
          {claiming && <Claim m={m} done={() => { setClaiming(false); badges.reload(); }} />}
        </section>
      )}
    </div>
  );
}
