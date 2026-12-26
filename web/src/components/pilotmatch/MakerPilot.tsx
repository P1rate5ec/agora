"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, EmptyState, ErrorState, SectionHeading, Skeleton, toast } from "@/components/kit";
import { errText, Facts, PlainText, useAct } from "@/components/missingpiece/common";
import { PageHeader, StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { pilotmatch, type Checkin, type Feedback, type LabProgress, type MakerPilot } from "@/lib/api/pilotmatch";
import { useApi } from "@/lib/useApi";
import { PilotForm } from "./PilotForm";
import { AgreementView, CHECKIN_LABELS, INVITE_LABELS, PILOT_OUTCOMES, PILOT_STATUS, PilotTermsView } from "./Terms";

const BACK = { href: "/pilot-match?tab=tools", label: "Pilot Match" };
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function PilotCard({ p }: { p: MakerPilot }) {
  const going = p.counts.accepted + p.counts.completed;
  return (
    <article className="card mp-card">
      <div className="mp-card-head">
        <CardTitle as="h2"><Link href={`/pilot-match/${encodeURIComponent(p.id)}`}>{p.title}</Link></CardTitle>
        <StatusTag status={p.status} label={PILOT_STATUS[p.status]} />
      </div>
      <PlainText text={p.tool_description} clamp />
      <p className="mp-meta">{p.status === "draft" ? "Not shared yet. Open it to look for labs."
        : `${going} of ${plural(p.target_labs, "lab", "labs")} on board${p.counts.invited ? `, ${p.counts.invited} still deciding` : ""}`}</p>
    </article>
  );
}

/** /pilot-match/{id}: the maker's own pilot. */
export function MakerPilotDetail({ id }: { id: string }) {
  const state = useApi(() => pilotmatch.get(id), [id]);
  const [editing, setEditing] = useState(false);
  const [busy, act] = useAct();
  if (state.error) {
    return <div className="mp"><PageHeader title="Pilot" back={BACK} />
      <ErrorState onRetry={state.reload} message={/not found/i.test(state.error) ? "This pilot does not exist, or it is not yours." : errText(new Error(state.error))} /></div>;
  }
  if (!state.data) return <div className="mp"><PageHeader title="Pilot" back={BACK} /><Skeleton variant="card" count={2} label="Loading the pilot" /></div>;
  const p = state.data;
  if (editing) {
    return <div className="mp"><PageHeader title={`Change ${p.title}`} topBarTitle="Edit draft" back={BACK} />
      <PilotForm editing={p} onCancel={() => setEditing(false)} onDone={(n) => { state.setData(n); setEditing(false); toast({ message: "Draft saved.", tone: "success" }); }} /></div>;
  }
  const taken = p.counts.invited + p.counts.accepted + p.counts.completed;
  const over = p.window_end !== null && new Date(p.window_end) <= new Date();
  const look = () => act(async () => {
    const next = await pilotmatch.open(p.id);
    const added = next.labs.length - p.labs.length;
    state.setData(next);
    toast({ message: added > 0 ? `We asked ${plural(added, "lab", "labs")}.` : "No new lab fits right now. We keep your pilot open; try again in a few days.", tone: added > 0 ? "success" : undefined });
  });
  const labs = p.status !== "draft" && (
    <section className="mp-section" aria-labelledby="pm-labs">
      <SectionHeading id="pm-labs" glyph="group">Labs</SectionHeading>
      {!p.labs.length ? <EmptyState compact glyph="seek" title="No lab asked yet" text="No group that wants pilots fits right now. Try again in a few days." />
        : <ul className="mp-list">{p.labs.map((l, i) => <li key={l.invite_id}><LabCard l={l} n={i + 1} /></li>)}</ul>}
    </section>);
  return (
    <div className="mp">
      <PageHeader title={p.title} topBarTitle="Your pilot" showTitleOnPhone back={BACK} />
      {labs}
      <section className="card mp-card" aria-label="The pilot">
        <div className="mp-card-head"><p className="mp-meta">Created <When at={p.created_at} /></p><StatusTag status={p.status} label={PILOT_STATUS[p.status]} /></div>
        <Fold when={p.status !== "draft"} label="What labs were shown"><PilotTermsView p={p} /></Fold>
        <div className="mp-acts">
          {p.status === "draft" && <><button type="button" className="btn btn-primary" disabled={busy || over} onClick={look}>{busy ? "Looking…" : "Look for labs"}</button>
            <button type="button" className="btn" onClick={() => setEditing(true)}>Change the draft</button></>}
          {p.status === "open" && taken < p.target_labs && !over && <button type="button" className="btn" disabled={busy} onClick={look}>{busy ? "Looking…" : "Look for more labs"}</button>}
          {p.status === "open" && <ConfirmButton label="Stop looking" danger={false} className="" yesLabel="Stop" question="Labs that did not answer yet are let go. Labs already trying it go on. Stop?"
            onConfirm={async () => { await act(async () => state.setData(await pilotmatch.close(p.id)), "Closed to new labs."); }} />}
        </div>
        {over && p.status !== "closed" && <p className="notice" role="note">The end date has passed, so no lab can join any more.{p.status === "draft" && " Change the draft first."}</p>}
        {p.status === "draft" && !over && <p className="small muted">We ask groups that said they want pilots and work on something close to this. After that, the terms are fixed.</p>}
      </section>
    </div>
  );
}

/** The terms matter most while they can still change; once labs were asked, the labs come first and these fold away. */
function Fold({ when, label, children }: { when: boolean; label: string; children: ReactNode }) {
  return when ? <details className="mp-details"><summary>{label}</summary><div className="mp-section">{children}</div></details> : <>{children}</>;
}

function LabCard({ l, n }: { l: LabProgress; n: number }) {
  const checkins = l.checkins ?? [];
  return (
    <article className="card mp-card">
      <div className="mp-card-head"><CardTitle>{l.lab_name || `Lab ${n}`}</CardTitle><StatusTag status={l.status === "invited" ? "pending" : l.status} label={INVITE_LABELS[l.status]} /></div>
      {l.status === "invited" && <p className="mp-meta">You see the name when they say yes.</p>}
      {l.status === "accepted" && !checkins.length && <p className="mp-meta">No check-in yet.</p>}
      <CheckinList items={checkins} />
      {l.feedback && <FeedbackView f={l.feedback} />}
      {l.agreement && <AgreementView a={l.agreement} dealId={l.escrow_deal_id} paymentSetUp={l.agreement.offers.payment_minor ? Boolean(l.escrow_deal_id) : null} />}
    </article>
  );
}

export function CheckinList({ items }: { items: Checkin[] }) {
  if (!items.length) return null;
  return (
    <ul className="mp-list" aria-label="Check-ins">{items.map((c, i) => (
      <li key={i}><p className="mp-meta"><strong>{CHECKIN_LABELS[c.status] ?? "Update"}</strong> · <When at={c.at} />{c.hours_spent > 0 && ` · ${plural(c.hours_spent, "hour", "hours")} spent`}</p>
        <PlainText text={c.note} /></li>))}</ul>
  );
}

export function FeedbackView({ f }: { f: Feedback }) {
  return <Facts rows={[["Verdict", PILOT_OUTCOMES[f.outcome]], ["Time saved", f.time_saved_hours > 0 ? plural(f.time_saved_hours, "hour", "hours") : ""], ["What got in the way", f.blockers],
    ["Comments", f.comments], ["Published", f.publish_verdict ? `“${f.verdict_text}”` : "No, only the two of you see this"]]} />;
}
