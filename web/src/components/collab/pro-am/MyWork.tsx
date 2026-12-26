"use client";
import Link from "next/link";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { PAGE, proam, type MyClaim } from "@/lib/api/proam";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Problem, RequestFacts, creditPromise, useAction } from "./common";
import { SubmitForm } from "./SubmitForm";

const STATUS: Record<string, string> = {
  pending: "Offer sent", assigned: "You are chosen", accepted: "Accepted", declined: "Not chosen", withdrawn: "You stepped back",
  released: "Released", expired: "Lapsed", cancelled: "Cancelled",
};

/** Where this stands and who has to act next, in one sentence. */
export function nextStep(c: MyClaim): string {
  const s = c.submission?.status;
  if (c.status === "accepted") return "Done. Your work was accepted.";
  if (s === "unreviewed") return "The researcher never answered. They can still accept it; you can also take your data back.";
  if (c.status === "pending") return "Waiting for the researcher to choose.";
  if (c.status === "assigned") {
    if (s === "submitted") return "Sent. The researcher has to check it.";
    if (!c.can_submit) return "The deadline has passed. Only the researcher can move it.";
    if (s === "rejected") return "Not accepted yet. Read why, then send it again.";
    return "Your turn: do the work and send it.";
  }
  if (c.status === "declined") return "The researcher did not take up this offer.";
  if (c.status === "released") return "The researcher freed your place.";
  if (c.status === "withdrawn") return "You stepped back from this.";
  return "This ended before any data was accepted.";
}

const STEPS = ["Offered", "Chosen", "Data sent", "Answered"];
const reached = (c: MyClaim) => (c.submission?.status === "accepted" || c.submission?.status === "rejected" ? 4
  : c.submission ? 3 : c.status === "assigned" ? 2 : 1);

function Claim({ c, reload }: { c: MyClaim; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const act = useAction();
  const req = useApi(async () => (open ? proam.request(c.request_id) : null), [open, c.request_id]);
  const s = c.submission;
  const done = async (fn: () => Promise<unknown>) => { if (await act.run(fn)) reload(); };
  return (
    <article className="card stack" aria-label={c.title}>
      <div className="spread">
        <h2 style={{ margin: 0 }}>{c.title}</h2>
        <StatusTag status={c.status} label={STATUS[c.status] ?? c.status} />
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        {[c.requester_name, c.deadline ? `due ${formatDay(c.deadline)}` : null].filter(Boolean).join(" · ")}
      </p>
      <ol className="row small" aria-label="Progress" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {STEPS.map((step, i) => <li key={step} className={i + 1 === reached(c) ? "tag state-tag state-turn" : i < reached(c) ? "tag state-tag state-good" : "tag state-tag state-quiet"} aria-current={i + 1 === reached(c) ? "step" : undefined}>{step}</li>)}
      </ol>
      <p style={{ margin: 0 }}><strong>{nextStep(c)}</strong></p>
      {s?.review_note && <p className="notice">From the researcher: {s.review_note}</p>}
      {c.resubmit_until && c.status === "assigned" && <p className="small">You can send it again until {formatDay(c.resubmit_until)}.</p>}
      {c.credit_type && <p className="small muted" style={{ margin: 0 }}>Promised: {creditPromise(c)}</p>}
      {c.status === "accepted" && c.credit_type === "assists" && <p className="small" style={{ margin: 0 }}>{c.credit_recorded
        ? <><Link href="/assists?tab=received">Accept your Assist</Link> to show it on your profile.</>
        : "Your Assist has not been sent yet. The researcher can try again later."}</p>}
      {c.escrow_deal_id && <p className="small"><Link href="/escrow">See the test payment draft</Link></p>}
      {c.status === "assigned" && c.credit_type === "paid" && !c.escrow_deal_id && <p className="notice">No test payment draft has been made yet. The researcher can make one.</p>}
      <div className="row">
        {c.available && <button type="button" className="btn btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Hide" : c.can_submit ? "Send your data" : "Details"}</button>}
        {s && ["submitted", "unreviewed", "rejected"].includes(s.status) && (
          <ConfirmButton label="Take back my data" question="Remove what you sent? The researcher can no longer accept it." yesLabel="Remove it" onConfirm={() => done(() => proam.takeBack(s.id))} />
        )}
        {(c.status === "pending" || c.status === "assigned") && (
          <ConfirmButton label="Withdraw" question="Step back from this request? Anything not yet accepted is removed." yesLabel="Withdraw" onConfirm={() => done(() => proam.withdraw(c.id))} />
        )}
      </div>
      <Problem error={act.error} />
      {open && (
        <Async state={req}>
          {(r) => r && (
            <div className="stack">
              <RequestFacts r={r} />
              {c.can_submit && <SubmitForm claimId={c.id} format={r.data_format} onSent={() => { setOpen(false); reload(); }} />}
            </div>
          )}
        </Async>
      )}
    </article>
  );
}

export function MyWork() {
  const [limit, setLimit] = useState(PAGE);
  const list = useApi(() => proam.myClaims(limit), [limit]);
  return (
    <Async state={list} empty={(d) => d.length === 0} emptyState={<EmptyState title="Nothing yet" text="When you offer to help with a request, its progress shows here." />}>
      {(rows) => (
        <div className="stack">
          {rows.map((c) => <Claim key={c.id} c={c} reload={list.reload} />)}
          {rows.length >= limit && limit < 200 && <button type="button" className="btn" onClick={() => setLimit(Math.min(200, limit + PAGE))}>Load more</button>}
        </div>
      )}
    </Async>
  );
}
