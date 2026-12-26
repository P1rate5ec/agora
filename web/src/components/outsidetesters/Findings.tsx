"use client";
// The findings a member may see in one programme, each with what they can do about it (the API's `can`).
import Link from "next/link";
import { useState } from "react";
import { outsideTesters, type Finding, type ProgrammeDetail } from "@/lib/api/outsidetesters";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { day, ErrorLine, timeLeft, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { ArbiterForm, DisputeForm, TriageForm } from "./FindingForms";
import { findingStatus, payoutLine, publicLine, SEVERITY } from "./words";
import { ReportContent } from "@/components/ReportContent";

const NONE: Record<string, [string, string]> = {
  tester: ["No findings yet", "Send one in when the system gets something wrong."],
  owner: ["No findings yet", "Findings from testers show up here. You get a notification."],
  arbiter: ["Nothing to decide", "You only see findings that the owner and the tester disagree about."],
};

export function Findings({ programme: p, reload }: { programme: ProgrammeDetail; reload: () => void }) {
  const state = useApi(() => outsideTesters.findings(p.id), [p.id]);
  const [title, text] = NONE[p.your_role] ?? NONE.tester!;
  return (
    <Async state={state} skeleton="card" skeletonCount={2} empty={(d) => d.length === 0} emptyState={<EmptyState k="outside" title={title} text={text} compact />}>
      {(all) => <div className="stack">{all.map((f) => <FindingCard key={f.id} programmeId={p.id} f={f} all={all} onDone={() => { state.reload(); reload(); }} />)}</div>}
    </Async>
  );
}

function dueLine(f: Finding): string {
  if (f.status === "submitted" && f.triage_due_at) {
    const left = timeLeft(f.triage_due_at);
    return left ? `The owner has ${left} left to answer (${day(f.triage_due_at)})` : `The owner promised an answer by ${day(f.triage_due_at)}`;
  }
  if (f.status === "disputed" && f.dispute_due_at) return `The arbiter decides by ${day(f.dispute_due_at)}`;
  return "";
}

function FindingCard({ programmeId, f, all, onDone }: { programmeId: string; f: Finding; all: Finding[]; onDone: () => void }) {
  const [ask, setAsk] = useState(false);
  const act = useAct(onDone);
  const can = (a: Finding["can"][number]) => f.can.includes(a);
  const first = f.duplicate_of ? all.find((o) => o.id === f.duplicate_of) : undefined;
  const pay = payoutLine(f);
  return (
    <article className="card" style={{ margin: 0 }} aria-label={f.title}>
      <h3 style={{ fontSize: 18, marginBottom: 4, overflowWrap: "anywhere" }}>{f.title}</h3>
      <p className="muted small">{[findingStatus(f), `${SEVERITY[f.severity_final ?? f.severity_claimed]} severity`, `sent ${day(f.submitted_at)}`, f.tester_name ? `by ${f.tester_name}` : ""].filter(Boolean).join(" · ")}</p>
      {dueLine(f) && <p className="small">{dueLine(f)}</p>}
      <p className={css.text}>{f.body}</p>
      <div><ReportContent surface="outsidetesters:finding" id={f.id} what="this finding" /></div>
      {f.evidence.length > 0 && (
        <details style={{ marginTop: 12 }}>
          <summary>{f.evidence.length === 1 ? "1 answer from the room" : `${f.evidence.length} answers from the room`}</summary>
          <ul className={css.list}>{f.evidence.map((x) => <li key={x.probe_id} className={css.item} style={{ padding: "10px 0" }}><p className={css.text}><strong style={{ fontWeight: 500 }}>{x.question}</strong></p><p className={css.text}>{x.answer}</p>{x.real === false && <span className={css.sub}>Practice room: the system did not really run.</span>}</li>)}</ul>
        </details>)}
      <dl className="kv" style={{ margin: "16px 0" }}>
        {f.triage_note && <div><dt>Owner</dt><dd className={css.text}>{f.triage_note}</dd></div>}
        {first && <div><dt>Same as</dt><dd>{first.title}</dd></div>}
        {f.dispute_statement && <div><dt>Tester to arbiter</dt><dd className={css.text}>{f.dispute_statement}</dd></div>}
        {f.arbiter_note && <div><dt>Arbiter</dt><dd className={css.text}>{f.arbiter_note}</dd></div>}
        {pay && <div><dt>Bounty</dt><dd>{pay}{[f.deal_id, f.extra_deal_id].map((d, i) => d && <span key={d}>{" "}<Link href={`/escrow/${encodeURIComponent(d)}`}>{i ? "See the second agreement" : "See the agreement"}</Link></span>)}</dd></div>}
        {["submitted", "accepted", "disputed"].includes(f.status) || f.details_public ? <div><dt>Public</dt><dd>{publicLine(f)}</dd></div> : null}
      </dl>
      {can("triage") && <TriageForm programmeId={programmeId} finding={f} others={all} onDone={onDone} />}
      {can("arbitrate") && <ArbiterForm programmeId={programmeId} finding={f} onDone={onDone} />}
      {ask && can("dispute") && <DisputeForm programmeId={programmeId} finding={f} onDone={() => { setAsk(false); onDone(); }} />}
      <div className="row">
        {can("dispute") && !ask && <button type="button" className="btn btn-sm" onClick={() => setAsk(true)}>Ask the arbiter</button>}
        {can("withdraw") && <ConfirmButton label="Withdraw" question="Withdraw it for good? Its text is deleted." yesLabel="Withdraw" onConfirm={async () => { await act.run(() => outsideTesters.withdrawFinding(programmeId, f.id), "The finding is withdrawn"); }} />}
        {can("publish_details") && <ConfirmButton label="Publish the details" question="Publish the full text? Anybody can then read it." yesLabel="Publish" danger={false} onConfirm={async () => { await act.run(() => outsideTesters.disclose(programmeId, f.id), "The details are public"); }} />}
        {can("publish_early") && <ConfirmButton label="Make it public now" question="Bring the public date forward to today? The tester may then publish the details." yesLabel="Yes, today" danger={false} onConfirm={async () => { await act.run(() => outsideTesters.disclose(programmeId, f.id), "The finding is public"); }} />}
        {can("arrange_payout") && <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} onClick={() => void act.run(() => outsideTesters.arrangePayout(programmeId, f.id), "The escrow agreement is ready to sign")}>Arrange the bounty</button>}
      </div>
      <ErrorLine error={act.error} />
    </article>
  );
}
