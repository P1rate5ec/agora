"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { WhenEnabled } from "@/components/WhenEnabled";
import { Glyph } from "@/components/Glyph";
import { Select } from "@/components/kit/Select";
import { ErrorLine, Next, State, Technical, fileName, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { Async, EmptyState } from "@/components/ui";
import { cleantitle, type Finding, type Report } from "@/lib/api/cleantitle";
import { escrow } from "@/lib/api/escrow";
import { ITEM_LABEL } from "@/lib/api/ipregistry";
import { download } from "@/lib/browserCrypto";
import { formatAbsolute, formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { licenceName } from "@/components/ipregistry/words";

const USE = { research: "research", commercial: "commercial use", redistribution: "passing it on" };
const LEVEL = { conflict: { tone: "bad", k: "dispute", word: "Conflict" }, warning: { tone: "warn", k: "caution", word: "Check this" }, info: { tone: "quiet", k: "read", word: "Good to know" } } as const;
const planLine = (r: Report) => `${USE[r.intended_use.purpose]}${r.intended_use.field ? ` in ${r.intended_use.field}` : ""}, ${formatDay(r.intended_use.on)}${r.intended_use.derivative ? "" : ", unchanged"}`;
const kindName = (k?: string) => ITEM_LABEL[(k ?? "") as "dataset"] ?? "Source";

export function ReportState({ r }: { r: Report }) {
  if (r.out_of_date) return <State tone="quiet" k="forget">Out of date</State>;
  return r.status === "conflicts" ? <State tone="bad" k="dispute">{r.summary}</State> : r.status === "warnings" ? <State tone="warn" k="caution">{r.summary}</State> : <State tone={r.upstream.length ? "ok" : "quiet"} k={r.upstream.length ? "done" : "question"}>{r.summary}</State>;
}

export function History({ onNew }: { onNew: () => void }) {
  const state = useApi(() => cleantitle.mine(), []);
  return (
    <Async state={state} empty={(d) => !d.reports.length} emptyState={<EmptyState k="clean" title="No checks yet" text="Check an item before you build on it, buy it or sell it." actions={[{ label: "Check an item", onClick: onNew }]} />}>
      {(d) => <ul className={s.list}>{d.reports.map((r) => (
        <li key={r.report_id} className={`card ${s.item}`}><Glyph k="clean" size="lg" /><div className={s.body}><h2 className={s.title}><Link href={`/clean-title/${encodeURIComponent(r.report_id)}`}>{r.item_title}</Link></h2>
          <p className={s.meta}>For {planLine(r)} · checked {formatDay(r.checked_at)}{r.deal_id ? " · on a deal" : ""}</p><ReportState r={r} /></div></li>))}</ul>}
    </Async>
  );
}

function FindingCard({ f }: { f: Finding }) {
  const l = LEVEL[f.severity];
  return (
    <li className="card stack">
      <State tone={l.tone} k={l.k}>{l.word}</State>
      {f.upstream.title && <h3 className={s.title}>{f.upstream.title}<span className={s.meta}> · {kindName(f.upstream.item_kind)}{f.upstream.licence ? ` · ${licenceName(f.upstream.licence)}` : ""}</span></h3>}
      <p className="flush">{f.message}</p>
      <Next>{f.next_step}</Next>
      {f.links.length > 0 && <p className={`${s.actions} small flush`}>{f.links.map((x, i) => (x.title_id ? <Link key={i} href={`/ip-registry/titles/${encodeURIComponent(x.title_id)}`}>{x.label}</Link> : x.url && /^https?:\/\//.test(x.url) ? <a key={i} href={x.url} target="_blank" rel="noreferrer nofollow ugc">{x.label}</a> : null))}</p>}
    </li>
  );
}

const FINISHED = ["cancelled", "completed", "refunded", "expired", "resolved"];
function Attach({ r, onChange }: { r: Report; onChange: (r: Report) => void }) {
  const deals = useApi(() => escrow.list(), []);
  const [id, setId] = useState("");
  const { error, run } = useAct();
  const mine = (deals.data ?? []).filter((d) => d.your_role !== "arbiter" && !FINISHED.includes(d.state));
  if (deals.error) return <p className="small muted flush">Your deals could not be loaded, so this report cannot be attached right now.</p>;
  if (deals.data && !mine.length) return <p className="small muted flush">You have no open deal to attach this to.</p>;
  return (
    <div className="stack">
      <div className="field"><label htmlFor="ct-deal">Deal</label><Select id="ct-deal" value={id} onChange={setId} disabled={!mine.length} options={mine.map((d) => ({ value: d.id, label: d.title }))} /></div>
      <p className="small muted flush">The other side can then read the whole report, including the names of sources that only you can see. It stays with the deal.</p>
      <ErrorLine text={error} />
      <div><ConfirmButton label="Attach to this deal" danger={false} disabled={!id} question="Attach it? This cannot be undone." yesLabel="Attach" onConfirm={async () => { await run(async () => onChange(await cleantitle.attach(r.report_id, id)), "Attached to the deal"); }} /></div>
    </div>
  );
}

function plain(r: Report): string {
  return [`Clean Title: ${r.item_title}`, `Checked ${formatAbsolute(r.checked_at)} for ${planLine(r)}`, r.summary, "", ...r.findings.flatMap((f) => [`[${LEVEL[f.severity].word}] ${f.upstream.title ?? ""}`, f.message, `Next: ${f.next_step}`, ""]), "Declared sources", ...r.upstream.map((u) => `- ${u.title} (${kindName(u.item_kind)}), ${licenceName(u.licence)}`), "", `SHA-256 of the report on Agora: ${r.report_sha256}`, "", r.statement, ""].join("\n");
}

export function ReportView({ r, onChange, onAgain }: { r: Report; onChange: (r: Report) => void; onAgain: () => void }) {
  const router = useRouter();
  const { error, run } = useAct();
  const order = { conflict: 0, warning: 1, info: 2 };
  return (
    <div className="stack">
      <section className="card stack" aria-label="Result">
        <ReportState r={r} />
        {r.out_of_date && <div className="alert alert-warning"><p className="flush">{r.out_of_date_reasons.join(" ")} The findings below are what was true on {formatDay(r.checked_at)}.</p></div>}
        <dl className="kv"><div><dt>Item</dt><dd>{r.can_open_item ? <Link href={`/ip-registry/titles/${encodeURIComponent(r.item_id)}`}>{r.item_title}</Link> : r.item_title} · {kindName(r.item_kind)}</dd></div><div><dt>Planned use</dt><dd>{planLine(r)}</dd></div><div><dt>Checked</dt><dd>{formatAbsolute(r.checked_at)}</dd></div></dl>
        <div className={s.actions}>
          {r.mine && r.can_open_item && <button type="button" className={`btn${r.out_of_date ? " btn-primary" : ""}`} onClick={onAgain}>Check again</button>}
          <button type="button" className="btn" onClick={() => download(new Blob([plain(r)], { type: "text/plain" }), fileName(r.item_title, "-clean-title.txt"))}>Download as text</button></div>
        <Technical rows={[["Fingerprint of this report", r.report_sha256]]} />
      </section>
      {r.findings.length > 0 && <section className="stack" aria-label="Findings"><h2>What we found</h2><ul className={s.list}>{[...r.findings].sort((a, b) => order[a.severity] - order[b.severity]).map((f, i) => <FindingCard key={i} f={f} />)}</ul></section>}
      {r.upstream.length > 0 && <section className="card stack" aria-label="Declared sources"><h2 className="flush">What it was declared to be built from</h2>
        <ul className={s.timeline}>{r.upstream.map((u, i) => <li key={i} style={{ marginLeft: Math.min(u.depth - 1, 4) * 16 }}>{u.title} <span className={s.meta}>{kindName(u.item_kind)} · {licenceName(u.licence)}</span></li>)}</ul></section>}
      {r.deal_id ? <p className="notice" role="note">This report is attached to a deal. Both sides can read it, and it stays there.</p>
        : r.mine && <WhenEnabled module="escrow"><section className="card stack" aria-label="Attach to a deal"><h2 className="flush">Use it in a deal</h2>{r.out_of_date ? <p className="muted small flush">Check again first; this report is out of date.</p> : <Attach r={r} onChange={onChange} />}</section></WhenEnabled>}
      <ErrorLine text={error} />
      {r.mine && !r.deal_id && <div><ConfirmButton label="Delete this report" question="Delete it for good?" yesLabel="Delete" onConfirm={async () => { if (await run(() => cleantitle.remove(r.report_id), "Deleted")) router.push("/clean-title"); }} /></div>}
      <p className="small muted">{r.statement}</p>
    </div>
  );
}
