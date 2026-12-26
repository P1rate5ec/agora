"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { BlockReport } from "@/components/BlockReport";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async, StatusTag } from "@/components/ui";
import { EQUIPMENT, fieldOrder, proam, type Offer, type ProamRequestView, type Sent } from "@/lib/api/proam";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { AmateurProfileView, Field, Problem, endOfDay, useAction } from "./common";
import { ReportContent } from "@/components/ReportContent";

type Done = (fn: () => Promise<unknown>) => Promise<void>;
const OFFER: Record<string, string> = {
  pending: "Offered", assigned: "Chosen", accepted: "Work accepted", declined: "Declined", withdrawn: "Stepped back",
  released: "Released", expired: "Lapsed", cancelled: "Cancelled",
};
const SENT: Record<string, string> = {
  submitted: "Waiting for your check", accepted: "Accepted", rejected: "Sent back", withdrawn: "Taken back", unreviewed: "Never answered",
};
const show = (v: unknown) => (typeof v === "boolean" ? (v ? "yes" : "no") : v === undefined || v === null ? "" : String(v));

function OfferRow({ o, r, waitingData, done }: { o: Offer; r: ProamRequestView; waitingData: boolean; done: Done }) {
  return (
    <li className="card stack">
      <div className="spread">
        <strong>{o.user_id ? <Link href={`/profile/${o.user_id}`}>{o.display_name}</Link> : o.display_name}</strong>
        <StatusTag status={o.status} label={OFFER[o.status] ?? o.status} />
      </div>
      <p className="small muted" style={{ margin: 0 }}>{[o.region, o.equipment.map((x) => EQUIPMENT[x] ?? x).join(", "), o.tier].filter(Boolean).join(" · ")}</p>
      {o.note && <p className="small" style={{ margin: 0 }}>{o.note}</p>}
      <div><ReportContent surface="proam:offer" id={o.claim_id} what="this offer" /></div>
      {o.user_id && <AmateurProfileView userId={o.user_id} name={o.display_name} />}
      {o.status === "pending" && (
        <div className="row">
          <ConfirmButton label="Choose" danger={false} className="btn-sm btn-primary" yesLabel="Choose them"
            question={r.credit_type === "paid" ? `Choose ${o.display_name}? A test payment draft is made; no real money moves.` : `Choose ${o.display_name}?`}
            onConfirm={() => done(() => proam.choose(o.id, true))} />
          <ConfirmButton label="Decline" question={`Decline ${o.display_name}'s offer?`} yesLabel="Decline" onConfirm={() => done(() => proam.choose(o.id, false))} />
        </div>
      )}
      {o.status === "assigned" && !waitingData && (
        <div className="row"><ConfirmButton label="Release" question={`Free ${o.display_name}'s place? They can no longer send data for this.`} yesLabel="Release" onConfirm={() => done(() => proam.release(o.id))} /></div>
      )}
      {r.credit_type === "paid" && (o.status === "assigned" || o.status === "accepted") && (o.escrow_deal_id
        ? <p className="small" style={{ margin: 0 }}><Link href="/escrow">See the test payment draft</Link></p>
        : <div className="notice">No test payment draft was made. <button type="button" className="btn btn-sm" onClick={() => done(() => proam.paymentDraft(o.id))}>Try again</button></div>)}
    </li>
  );
}

function SentRow({ s, r, done }: { s: Sent; r: ProamRequestView; done: Done }) {
  const names = [...new Set([...fieldOrder(r.data_format), ...Object.keys(s.metadata)])].filter((n) => n in s.metadata);
  return (
    <li className="card stack">
      <div className="spread"><strong>{s.display_name} · {formatDay(s.created_at)}</strong><StatusTag status={s.status} label={SENT[s.status] ?? s.status} /></div>
      {names.length > 0 && (
        <dl>{names.map((n) => <div key={n} className="row"><dt className="muted">{n}</dt><dd>{show(s.metadata[n])} {r.data_format.fields[n]?.unit ?? ""}</dd></div>)}</dl>
      )}
      {s.notes && <p className="small" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{s.notes}</p>}
      {s.links.length > 0 && <ul className="small">{s.links.map((l) => <li key={l}><a href={l} target="_blank" rel="noopener noreferrer nofollow">{l}</a></li>)}</ul>}
      {s.review_note && <p className="small muted">You wrote: {s.review_note}</p>}
      {(s.status === "submitted" || s.status === "unreviewed") && (
        <div className="row">
          <ConfirmButton label="Accept" danger={false} className="btn-sm btn-primary" yesLabel="Accept"
            question="Accept this? The credit you promised is given now." onConfirm={() => done(() => proam.decide(s.id, true, ""))} />
          <AskButton label="Send back" prompt="What needs to change (they see this)" submitLabel="Send back" required danger
            onSubmit={(note) => done(() => proam.decide(s.id, false, note))} />
        </div>
      )}
      {s.credit && <p className="small" style={{ margin: 0 }}>Credit: {s.credit.note}</p>}
      <div><ReportContent surface="proam:submission" id={s.id} what="what was sent" /></div>
      {s.credit && !s.credit.recorded && (r.credit_type === "co_authorship" || r.credit_type === "assists") && (
        <div className="row"><button type="button" className="btn btn-sm" onClick={() => done(() => proam.retryCredit(s.id))}>Record the credit again</button></div>
      )}
    </li>
  );
}

/** Everything the researcher does with one request: choose helpers, check data, deadline, matches, close. */
export function ManageRequest({ r, onChanged, onEdit }: { r: ProamRequestView; onChanged: () => void; onEdit: () => void }) {
  const data = useApi(async () => {
    const [offers, sent, matches] = await Promise.all([proam.offers(r.id), proam.submissions(r.id), proam.matches(r.id)]);
    return { offers, sent, matches };
  }, [r.id]);
  const act = useAction();
  const [day, setDay] = useState("");
  const done: Done = async (fn) => { if (await act.run(fn)) { data.reload(); onChanged(); } };
  const movable = ["open", "expired", "pending_review"].includes(r.status);
  return (
    <div className="stack">
      <Problem error={act.error} />
      <Async state={data}>
        {({ offers, sent, matches }) => {
          const live = offers.some((o) => ["pending", "assigned", "accepted"].includes(o.status));
          return (
            <div className="stack">
              <h3>Data sent to you</h3>
              {sent.length === 0 ? <p className="muted small">Nothing yet.</p>
                : <ul className="stack" style={{ listStyle: "none", padding: 0 }}>{sent.map((s) => <SentRow key={s.id} s={s} r={r} done={done} />)}</ul>}
              <h3>Offers</h3>
              {offers.length === 0 ? <p className="muted small">No one has offered yet.</p>
                : <ul className="stack" style={{ listStyle: "none", padding: 0 }}>{offers.map((o) =>
                  <OfferRow key={o.id} o={o} r={r} done={done} waitingData={sent.some((s) => s.claim_id === o.id && s.status === "submitted")} />)}</ul>}
              {r.status === "open" && matches.length > 0 && (
                <details>
                  <summary>Amateurs whose equipment fits ({matches.length})</summary>
                  <ul>{matches.map((m) => <li key={m.user_id}><Link href={`/profile/${m.user_id}`}>{m.display_name}</Link>
                    <span className="small muted"> {[m.region, m.equipment.map((x) => EQUIPMENT[x] ?? x).join(", ")].filter(Boolean).join(" · ")}</span>
                    <AmateurProfileView userId={m.user_id} name={m.display_name} /></li>)}</ul>
                </details>
              )}
              {offers.filter((o) => o.user_id && o.status !== "declined").slice(0, 3).map((o) =>
                <details key={o.user_id}><summary>Block or report {o.display_name}</summary><BlockReport targetId={o.user_id!} userId={o.user_id!} name={o.display_name} /></details>)}
              <div className="row">
                {!live && r.status !== "closed" && <button type="button" className="btn btn-sm" onClick={onEdit}>Edit request</button>}
                {r.status !== "closed" && (
                  <ConfirmButton label="Close request" yesLabel="Close it" question="Close this request? Open offers are turned down. Data already sent stays for you to answer."
                    onConfirm={() => done(() => proam.close(r.id))} />
                )}
              </div>
            </div>
          );
        }}
      </Async>
      {movable && (
        <form className="row" aria-label="Move the deadline" onSubmit={(ev: FormEvent) => { ev.preventDefault(); if (day) void done(() => proam.deadline(r.id, endOfDay(day))); }}>
          <Field id={`dl-${r.id}`} label="New deadline"><input id={`dl-${r.id}`} type="date" required value={day} min={new Date().toISOString().slice(0, 10)} onChange={(ev) => setDay(ev.target.value)} /></Field>
          <button type="submit" className="btn btn-sm">{r.status === "expired" ? "Reopen with this date" : "Move deadline"}</button>
        </form>
      )}
    </div>
  );
}
