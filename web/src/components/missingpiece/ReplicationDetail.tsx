"use client";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, EmptyState, ErrorState, SectionHeading, SegmentedControl, Skeleton } from "@/components/kit";
import { PageHeader, StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { replications, type ReplicationDetail as Detail, type ReplicationOutcome, type ReplicationResult } from "@/lib/api/missingpiece";
import { useApi } from "@/lib/useApi";
import { errText, Facts, OutLink, PersonLine, PersonLink, PlainText, Safety, useAct } from "./common";
import { ReplicationStatus, SUBJECT_LABELS } from "./Replications";
import { ReportContent } from "@/components/ReportContent";

const BACK = { href: "/replicate", label: "Replicate This" };
const OUTCOMES: Record<ReplicationOutcome, string> = { replicated: "Same result", partially: "Partly the same", not_replicated: "Different result" };

export function ReplicationDetail({ id }: { id: string }) {
  const state = useApi(() => replications.get(id), [id]);
  const [reporting, setReporting] = useState(false);
  const [, act] = useAct();
  if (state.error) {
    return <div className="mp"><PageHeader title="Replication" back={BACK} />
      <ErrorState onRetry={state.reload} message={/not found/i.test(state.error) ? "This challenge does not exist, or you cannot see it." : errText(new Error(state.error))} /></div>;
  }
  if (!state.data) return <div className="mp"><PageHeader title="Replication" back={BACK} /><Skeleton variant="card" count={2} label="Loading the challenge" /></div>;
  const c = state.data;
  return (
    <div className="mp">
      <PageHeader title={c.title} topBarTitle="Replication" showTitleOnPhone back={BACK} />
      <section className="card mp-card" aria-label="The challenge">
        <div className="mp-card-head">
          <p className="mp-meta">Posted by {c.mine ? "you" : <PersonLink id={c.owner_id} name={c.owner_name} />} · <When at={c.created_at} /></p>
          <ReplicationStatus c={c} />
        </div>
        <PlainText text={c.description || "No instructions were added."} />
        <Facts rows={[[SUBJECT_LABELS[c.subject_kind] ?? "From", <Source key="s" id={c.subject_id} />], ["Code", c.code_url && <OutLink url={c.code_url} label="Open the code" />],
          ["Data", c.data_url && <OutLink url={c.data_url} label="Open the data" />],
          ["Progress", `${c.agreeing} of ${c.required_agreeing} independent replications${c.badges.length ? ". The result holds up." : ""}`]]} />
        <div className="mp-acts">
          {!c.mine && c.status === "open" && !c.reported_by_me && <button type="button" className="btn btn-primary" onClick={() => setReporting(true)}>Report your result</button>}
          {!c.mine && c.reported_by_me && <p className="mp-text"><strong>You reported on this.</strong></p>}
          {c.mine && c.status === "open" && <ConfirmButton label="Close the challenge" danger={false} className="" yesLabel="Close it" question="No more reports after this. Close it?"
            onConfirm={async () => { if (await act(() => replications.close(c.id), "Closed.")) state.reload(); }} />}
        </div>
      </section>
      <section className="mp-section" aria-labelledby="rp-results">
        <SectionHeading id="rp-results" glyph="verify">Reports</SectionHeading>
        {!c.results.length ? <EmptyState compact glyph="study" title="No report yet" text={c.mine ? "You get a notification when someone reports." : "Repeat it and be the first to report. A different result is just as useful."} />
          : <ul className="mp-list">{c.results.map((r) => <li key={r.id}><ResultCard r={r} c={c} onChange={state.reload} /></li>)}</ul>}
      </section>
      <div><ReportContent surface="missingpiece:challenge" id={c.id} what="this call to repeat work" mine={c.mine} /></div>
      {!c.mine && <Safety id={c.owner_id} name={c.owner_name} />}
      {reporting && <ReportSheet c={c} onClose={() => setReporting(false)} onDone={() => { setReporting(false); state.reload(); }} />}
    </div>
  );
}

/** What is being repeated: a DOI or an address opens, anything else is shown as typed. */
function Source({ id }: { id: string }) {
  const doi = id.trim().replace(/^doi:\s*/i, "");
  if (/^10\.\d{4,9}\/\S+$/.test(doi)) return <OutLink url={`https://doi.org/${encodeURI(doi)}`} label={doi} />;
  return /^https?:\/\//i.test(id) ? <OutLink url={id} label="Open it" /> : <>{id}</>;
}

function ResultCard({ r, c, onChange }: { r: ReplicationResult; c: Detail; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(r.owner_response);
  const [busy, act] = useAct();
  const id = `rp-answer-${r.id}`;
  return (
    <article className="card mp-card">
      <div className="mp-card-head">
        <PersonLine id={r.user_id} name={r.display_name}><When at={r.created_at} /> · {r.independent ? "independent of the author" : "not independent of the author, so it does not count"}</PersonLine>
        <StatusTag status={r.outcome} label={OUTCOMES[r.outcome] ?? "Reported"} />
      </div>
      <PlainText text={r.report || "No report text."} />
      <div><ReportContent surface="missingpiece:result" id={r.id} what="this report" /></div>
      {r.artifact_hashes.length > 0 && (
        <details className="mp-details"><summary className="small">Fingerprints of their files ({r.artifact_hashes.length})</summary>
          {r.artifact_hashes.map((h) => <p key={h} className="mp-hash"><code>{h}</code></p>)}</details>)}
      {r.owner_response && !editing && <div className="mp-why"><strong>{c.mine ? "You answered" : `${c.owner_name} answered`}</strong><PlainText text={r.owner_response} /></div>}
      {c.mine && !editing && <div className="mp-acts"><button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>{r.owner_response ? "Change your answer" : "Answer"}</button></div>}
      {editing && (
        <form className="mp-section" aria-label={`Answer ${r.display_name}`} onSubmit={async (e) => {
          e.preventDefault();
          if (text.trim() && await act(() => replications.respond(r.id, text.trim()), "Saved.")) { setEditing(false); onChange(); }
        }}>
          <div className="field"><label htmlFor={id}>Your answer, visible to everyone</label>
            <textarea id={id} rows={3} maxLength={5000} value={text} onChange={(e) => setText(e.target.value)} /></div>
          <div className="mp-acts"><button type="submit" className="btn btn-primary btn-sm" disabled={busy || !text.trim()}>Save answer</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button></div>
        </form>)}
    </article>
  );
}

function ReportSheet({ c, onClose, onDone }: { c: Detail; onClose: () => void; onDone: () => void }) {
  const [outcome, setOutcome] = useState<ReplicationOutcome>("replicated");
  const [report, setReport] = useState("");
  const [hashes, setHashes] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, act] = useAct();
  return (
    <BottomSheet open onClose={onClose} title="Report your result" width={560} description="One report per person. Everyone who can see the challenge can read it, with your name."
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="rp-report" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send report"}</button></div>}>
      <form id="rp-report" className="mp-form" noValidate onSubmit={async (e) => {
        e.preventDefault();
        const list = hashes.split(/[\s,]+/).filter(Boolean);
        if (!report.trim()) { setErr("Write a few lines about what you did."); return; }
        if (list.some((h) => !/^(sha256:)?[0-9a-f]{64}$/i.test(h))) { setErr("A fingerprint is a SHA-256: 64 letters and digits."); return; }
        setErr(null);
        if (await act(() => replications.report(c.id, { outcome, report: report.trim(), artifact_hashes: list }), "Reported. Thank you.")) onDone();
      }}>
        <div className="field"><span>What came out?</span>
          <SegmentedControl label="What came out?" value={outcome} onChange={(v) => setOutcome(v as ReplicationOutcome)} size="sm"
            options={[{ value: "replicated", label: "Same" }, { value: "partially", label: "Partly" }, { value: "not_replicated", label: "Different" }]} /></div>
        <div className="field"><label htmlFor="rp-r">What did you do, and what did you see?</label>
          <textarea id="rp-r" rows={6} maxLength={10000} value={report} onChange={(e) => setReport(e.target.value)} /></div>
        <div className="field"><label htmlFor="rp-h">Fingerprints of your data or code (optional)</label>
          <textarea id="rp-h" rows={2} value={hashes} onChange={(e) => setHashes(e.target.value)} aria-describedby="rp-h-h" />
          <span className="hint" id="rp-h-h">SHA-256, one per line. It lets you show later that your files did not change.</span></div>
        {err && <p className="mp-err" role="alert">{err}</p>}
      </form>
    </BottomSheet>
  );
}
