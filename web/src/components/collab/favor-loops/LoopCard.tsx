"use client";
// One loop: the circle of favours, the next step, and the buttons for it.
import { StatusTag } from "@/components/ui";
import Link from "next/link";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { formatDay } from "@/lib/format";
import { useFeatureOff } from "@/lib/useFeatures";
import { favorApi, MIN_NOTE, categoryLabel, type Leg, type Listing, type Loop } from "./api";
import { LoopNotes } from "./LoopNotes";
import { circleSentence, errorText, hoursText, legSentence, loopState } from "./words";
import s from "./favor.module.css";
import { ReportContent } from "@/components/ReportContent";

type Run = (act: () => Promise<Loop>) => Promise<void>;

function Details({ label, listing }: { label: string; listing: Listing }) {
  return (
    <p className="small flush">
      <strong>{label}:</strong> {listing.title}. {listing.description !== listing.title && listing.description}{" "}
      <span className="muted">
        {categoryLabel(listing.category)}, {hoursText(listing.hours)}, {listing.remote_ok ? "remote is fine" : "in person"}
        {listing.region && `, ${listing.region}`}
      </span>
    </p>
  );
}

function Confirming({ leg, run, busy }: { leg: Leg; run: Run; busy: boolean }) {
  const [note, setNote] = useState("");
  const noThanks = useFeatureOff("assists");
  const left = MIN_NOTE - note.trim().length;
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); if (left <= 0) void run(() => favorApi.confirm(leg.id, "done", note.trim())); }}>
      <div className="field">
        <label htmlFor={`done-${leg.id}`}>What was the help, and what did it unblock?</label>
        <textarea id={`done-${leg.id}`} rows={3} maxLength={2000} value={note} aria-describedby={`done-hint-${leg.id}`} onChange={(e) => setNote(e.target.value)} />
        <span className="hint" id={`done-hint-${leg.id}`}>
          {noThanks ? `${leg.giver_name} can read it.` : `This becomes a thank-you (an assist) to ${leg.giver_name}.`}{left > 0 ? ` ${left} more characters needed.` : ""}
        </span>
      </div>
      <div className="row"><button type="submit" className="btn btn-sm btn-primary" disabled={busy || left > 0}>Confirm I got this help</button></div>
    </form>
  );
}

function Step({ leg, loop, run, busy }: { leg: Leg; loop: Loop; run: Run; busy: boolean }) {
  const otherId = leg.you_give ? leg.receiver_id : leg.you_get ? leg.giver_id : null;
  const otherName = leg.you_give ? leg.receiver_name : leg.giver_name;
  return (
    <div className={`${s.step}${leg.you_give || leg.you_get ? ` ${s.mine}` : ""} stack`}>
      <p className="flush"><strong>{legSentence(leg)}</strong></p>
      {!leg.gives && !leg.gets_for_receiver && <p className="small muted flush">Kind of help: {categoryLabel(leg.category)}</p>}
      {loop.status === "proposed" && leg.you_give && leg.need && <Details label="What they need" listing={leg.need} />}
      {loop.status === "proposed" && leg.you_get && leg.offer && <Details label="What they offer" listing={leg.offer} />}
      {loop.started && leg.status !== "pending" && (
        <p className="small flush"><span className="tag">{leg.status === "done" ? "Confirmed" : "Will not happen"}</span></p>
      )}
      {leg.note && <p className="small muted flush">Note: {leg.note}</p>}
      {leg.note && <div><ReportContent surface="favorloops:leg" id={leg.id} what="this note" /></div>}
      {otherId && <p className="small flush"><Link href={`/profile/${encodeURIComponent(otherId)}`}>View {otherName}’s profile</Link></p>}
      {leg.can_confirm && <Confirming leg={leg} run={run} busy={busy} />}
      {leg.can_fail && (
        <div className="row">
          <ConfirmButton label={leg.you_give ? "I cannot do this" : "This will not happen"} yesLabel="Yes, close it"
            question={leg.you_give ? "Close your favour without doing it?" : "Close this favour without the help?"}
            onConfirm={() => run(() => favorApi.confirm(leg.id, "failed", ""))} />
        </div>
      )}
      {leg.you_get && leg.assist_id && <p className="small flush">Your thank-you was sent. <Link href="/assists">See your thank-yous</Link></p>}
      {leg.you_get && leg.assist_missing && (
        <div className="stack">
          <p className="small flush">The favour is confirmed, but the thank-you was not recorded: {leg.assist_missing}.</p>
          <div className="row"><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(() => favorApi.sendThanks(leg.id))}>Send the thank-you again</button></div>
        </div>
      )}
    </div>
  );
}

export function LoopCard({ loop, focused, onChange }: { loop: Loop; focused?: boolean; onChange: (l: Loop) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run: Run = async (act) => {
    setBusy(true);
    setError("");
    try {
      onChange(await act());
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const state = loopState(loop);
  const mine = loop.legs.find((l) => l.you_give)?.gives;
  const headId = `loop-${loop.id}`;
  return (
    <article className="card stack" aria-labelledby={headId} id={`card-${loop.id}`} data-focused={focused || undefined}>
      <div className={`row ${s.head}`}>
        <h2 id={headId} className={s.title}>Loop of {loop.size}{mine ? `: you offer “${mine}”` : " people"}</h2>
        <StatusTag status={loop.status} label={state.label} />
      </div>
      <p className="flush" role="status">{state.next}</p>
      {loop.respond_by && <p className="small muted flush">Answer by {formatDay(loop.respond_by)}.</p>}
      {loop.finish_by && <p className="small muted flush">Confirm everything by {formatDay(loop.finish_by)}.</p>}
      <p className="small muted flush">{circleSentence(loop)}</p>
      <ol className={s.chain} aria-label="Who does what for whom">
        {loop.legs.map((leg, i) => (
          <li key={leg.id} className="stack" style={{ gap: 0 }}>
            <Step leg={leg} loop={loop} run={run} busy={busy} />
            {i < loop.legs.length - 1 && <span className={s.arrow} aria-hidden="true">↓</span>}
          </li>
        ))}
      </ol>
      <p className={`small muted ${s.back}`} aria-hidden="true">↺ and round to {loop.legs[0]?.giver_name === "You" ? "you" : loop.legs[0]?.giver_name} again</p>
      {loop.status === "proposed" && !loop.started && <p className="notice flush">Names are shown only once everyone accepts.</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {loop.status === "proposed" && (
        <div className="row">
          {!loop.my_answer && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(() => favorApi.respond(loop.id, true))}>Accept</button>}
          <ConfirmButton className="" label={loop.my_answer ? "Take back and decline" : "Decline"} yesLabel="Yes, decline"
            question="This ends the loop for everyone. Decline?" onConfirm={() => run(() => favorApi.respond(loop.id, false))} />
        </div>
      )}
      {loop.can_leave && (
        <div className="row">
          <ConfirmButton label="Step out of this loop" yesLabel="Yes, step out"
            question="Your unfinished favours, given and received, are closed. Your listings for them are paused. Step out?"
            onConfirm={() => run(() => favorApi.leave(loop.id))} />
        </div>
      )}
      {loop.started && <LoopNotes loopId={loop.id} open={loop.can_message} />}
    </article>
  );
}
