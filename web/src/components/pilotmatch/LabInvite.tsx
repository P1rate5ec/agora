"use client";
import Link from "next/link";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, ErrorState, SectionHeading, SegmentedControl, Skeleton, SwitchRow } from "@/components/kit";
import { errText, PersonLine, PlainText, Safety, useAct } from "@/components/missingpiece/common";
import { PageHeader, StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { pilotmatch, type CheckinStatus, type Feedback, type Invite, type InviteRow, type PilotOutcome } from "@/lib/api/pilotmatch";
import { useApi } from "@/lib/useApi";
import { CheckinList, FeedbackView } from "./MakerPilot";
import { AgreementView, CHECKIN_LABELS, INVITE_LABELS, PILOT_OUTCOMES, PilotTermsView } from "./Terms";
import { ReportContent } from "@/components/ReportContent";

const BACK = { href: "/pilot-match", label: "Pilot Match" };
const hoursOk = (v: string) => v.trim() === "" || (Number(v) >= 0 && Number(v) <= 10_000);

export function InviteCard({ i }: { i: InviteRow }) {
  return (
    <article className="card mp-card">
      <div className="mp-card-head">
        <CardTitle as="h2"><Link href={`/pilot-match/invites/${encodeURIComponent(i.invite_id)}`}>{i.title}</Link></CardTitle>
        <StatusTag status={i.status === "invited" ? "pending" : i.status} label={i.status === "invited" && i.i_can_answer ? "Waiting for you" : INVITE_LABELS[i.status]} />
      </div>
      <p className="mp-meta">For {i.group_name}{i.maker_name && ` · from ${i.maker_name}`} · <When at={i.created_at} /></p>
      <PlainText text={i.pilot.tool_description} clamp />
      {i.status === "invited" && !i.i_can_answer && <p className="mp-meta">An admin of the group answers this.</p>}
    </article>
  );
}

/** /pilot-match/invites/{id}: the lab's side, from the terms to the verdict. */
export function InviteDetail({ id }: { id: string }) {
  const state = useApi(() => pilotmatch.invite(id), [id]);
  if (state.error) {
    return <div className="mp"><PageHeader title="Pilot invite" back={BACK} />
      <ErrorState onRetry={state.reload} message={/not found/i.test(state.error) ? "This invite is gone, or your group did not get it." : errText(new Error(state.error))} /></div>;
  }
  if (!state.data) return <div className="mp"><PageHeader title="Pilot invite" back={BACK} /><Skeleton variant="card" count={2} label="Loading the invite" /></div>;
  const v = state.data;
  const running = v.status === "accepted" || v.status === "completed";
  return (
    <div className="mp">
      <PageHeader title={v.pilot.title} topBarTitle="Pilot invite" showTitleOnPhone back={BACK} />
      <section className="card mp-card" aria-label="The pilot">
        <div className="mp-card-head"><PersonLine id={v.maker_id} name={v.maker_name}>made this and invites {v.group_name}</PersonLine>
          <StatusTag status={v.status === "invited" ? "pending" : v.status} label={v.status === "invited" && v.i_can_answer ? "Waiting for you" : INVITE_LABELS[v.status]} /></div>
        {running && v.agreement ? <><PlainText text={v.pilot.tool_description} /><AgreementView a={v.agreement} dealId={v.escrow_deal_id} paymentSetUp={v.payment_set_up} /></> : <PilotTermsView p={v.pilot} />}
      </section>
      {v.status === "invited" && <Answer v={v} reload={state.reload} />}
      {running && <Progress v={v} reload={state.reload} />}
      <div><ReportContent surface="pilotmatch:pilot" id={v.pilot.id} what="this pilot" /></div>
      {v.maker_id && <Safety id={v.maker_id} name={v.maker_name ?? "the maker"} />}
    </div>
  );
}

function Answer({ v, reload }: { v: Invite; reload: () => void }) {
  const [agreed, setAgreed] = useState(false);
  const [busy, act] = useAct();
  if (!v.i_can_answer) return <p className="notice" role="note">An admin of {v.group_name} says yes or no for the group. Talk to them if you want to try this.</p>;
  if (v.pilot.status !== "open") return <p className="notice" role="note">The maker stopped looking for labs, so this cannot be accepted any more.</p>;
  return (
    <section className="card mp-card" aria-labelledby="pm-answer">
      <SectionHeading id="pm-answer" glyph="promise">Your group&apos;s answer</SectionHeading>
      <label className="check"><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> I read the terms above and accept them for {v.group_name}</label>
      <p className="small muted">We keep a copy of these terms for both sides. {v.pilot.statement} The maker then sees your group&apos;s name, never who is in it.{(v.pilot.offers.payment_minor ?? 0) > 0 && " The payment is set up in your name, so the maker also sees yours there."}</p>
      <div className="mp-acts">
        <button type="button" className="btn btn-primary" disabled={busy || !agreed} onClick={async () => { if (await act(() => pilotmatch.accept(v.invite_id), "You are in. The maker was told.")) reload(); }}>Try this tool</button>
        <ConfirmButton label="Decline" danger={false} className="" yesLabel="Decline" question="Say no for the whole group?"
          onConfirm={async () => { if (await act(() => pilotmatch.decline(v.invite_id), "Declined.")) reload(); }} />
      </div>
    </section>
  );
}

function Progress({ v, reload }: { v: Invite; reload: () => void }) {
  const checkins = useApi(() => pilotmatch.checkins(v.invite_id), [v.invite_id]);
  const feedback = useApi(() => pilotmatch.feedback(v.invite_id), [v.invite_id]);
  const [editing, setEditing] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const given = feedback.data ?? null;
  return (
    <>
      <section className="card mp-card" aria-labelledby="pm-checkins">
        <SectionHeading id="pm-checkins" glyph="ledger">Check-ins</SectionHeading>
        {checkins.error ? <ErrorState compact message={errText(new Error(checkins.error))} onRetry={checkins.reload} />
          : !checkins.data ? <Skeleton variant="row" count={2} label="Loading check-ins" />
            : checkins.data.length ? <CheckinList items={checkins.data} /> : <p className="muted">No check-in yet. A line now and then tells the maker how it goes.</p>}
        {v.status === "accepted" && <CheckinForm id={v.invite_id} onDone={checkins.reload} />}
      </section>
      <section className="card mp-card" aria-labelledby="pm-verdict">
        <SectionHeading id="pm-verdict" glyph="judge">Your verdict</SectionHeading>
        {feedback.error ? <ErrorState compact message={errText(new Error(feedback.error))} onRetry={feedback.reload} />
          : feedback.data === undefined ? <Skeleton variant="row" count={2} label="Loading your verdict" />
            : given && !editing ? <><FeedbackView f={given} />{v.i_can_answer && <div className="mp-acts"><button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Change or unpublish</button></div>}</>
              : v.i_can_answer && !given && !finishing ? <><p className="muted">Done trying it? Say how it went. That ends the check-ins.</p>
                <div className="mp-acts"><button type="button" className="btn" onClick={() => setFinishing(true)}>Finish the pilot</button></div></>
              : v.i_can_answer ? <VerdictForm id={v.invite_id} given={given} onCancel={() => { setEditing(false); setFinishing(false); }}
                onDone={(f) => { feedback.setData(f); setEditing(false); reload(); }} />
                : <p className="muted">An admin of {v.group_name} gives the verdict when you are done.</p>}
      </section>
    </>
  );
}

function CheckinForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [status, setStatus] = useState<CheckinStatus>("on_track");
  const [hours, setHours] = useState("");
  const [note, setNote] = useState("");
  const [busy, act] = useAct();
  return (
    <form className="mp-section" aria-label="Check in" onSubmit={async (e) => {
      e.preventDefault();
      if (await act(() => pilotmatch.checkin(id, { status, hours_spent: Number(hours) || 0, note: note.trim() }), "The maker can see your check-in.")) { setHours(""); setNote(""); onDone(); }
    }}>
      <SegmentedControl label="How is it going?" value={status} onChange={(s) => setStatus(s as CheckinStatus)} options={Object.entries(CHECKIN_LABELS).map(([value, label]) => ({ value, label }))} />
      <div className="field"><label htmlFor="pm-note">Note (optional)</label><textarea id="pm-note" rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      <div className="field"><label htmlFor="pm-hours">Hours spent since last time (optional)</label><input id="pm-hours" type="number" min={0} max={10000} step="0.5" value={hours} onChange={(e) => setHours(e.target.value)} /></div>
      <div className="mp-acts"><button type="submit" className="btn btn-primary" disabled={busy || !hoursOk(hours)}>{busy ? "Saving…" : "Check in"}</button></div>
    </form>
  );
}

function VerdictForm({ id, given, onDone, onCancel }: { id: string; given: Feedback | null; onDone: (f: Feedback) => void; onCancel: () => void }) {
  const [outcome, setOutcome] = useState<PilotOutcome>(given?.outcome ?? "worked");
  const [saved, setSaved] = useState(given?.time_saved_hours ? String(given.time_saved_hours) : "");
  const [blockers, setBlockers] = useState(given?.blockers ?? "");
  const [comments, setComments] = useState(given?.comments ?? "");
  const [publish, setPublish] = useState(given?.publish_verdict ?? false);
  const [text, setText] = useState(given?.verdict_text ?? "");
  const [busy, act] = useAct();
  return (
    <form className="mp-section" aria-label="Your verdict" onSubmit={async (e) => {
      e.preventDefault();
      await act(async () => onDone(await pilotmatch.sendFeedback(id, { outcome, time_saved_hours: Number(saved) || 0, blockers: blockers.trim(), comments: comments.trim(), publish_verdict: publish, verdict_text: text.trim() })), "Saved. The maker can read it.");
    }}>
      <SegmentedControl label="Did it work?" value={outcome} onChange={(o) => setOutcome(o as PilotOutcome)} options={[{ value: "worked", label: "Worked", name: PILOT_OUTCOMES.worked }, { value: "partly", label: "Partly", name: PILOT_OUTCOMES.partly }, { value: "did_not", label: "Did not", name: PILOT_OUTCOMES.did_not }]} />
      <div className="field"><label htmlFor="pm-block">What got in the way? (optional)</label><textarea id="pm-block" rows={2} maxLength={2000} value={blockers} onChange={(e) => setBlockers(e.target.value)} /></div>
      <div className="field"><label htmlFor="pm-com">Anything else for the maker? (optional)</label><textarea id="pm-com" rows={3} maxLength={4000} value={comments} onChange={(e) => setComments(e.target.value)} /></div>
      <div className="field"><label htmlFor="pm-saved">Hours it saved you (optional)</label><input id="pm-saved" type="number" min={0} max={10000} step="0.5" value={saved} onChange={(e) => setSaved(e.target.value)} /></div>
      <SwitchRow label="Publish a short verdict" hint="Every member can read it, with your group's name. You can take it back later." checked={publish} onChange={(e) => setPublish(e.target.checked)} />
      {publish && <div className="field"><label htmlFor="pm-text">Verdict for everyone</label><textarea id="pm-text" rows={2} maxLength={400} required value={text} onChange={(e) => setText(e.target.value)} /></div>}
      <div className="mp-acts"><button type="submit" className="btn btn-primary" disabled={busy || !hoursOk(saved) || (publish && !text.trim())}>{busy ? "Saving…" : given ? "Save changes" : "Send the verdict"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button></div>
      {!given && <p className="small muted">This ends the check-ins. You can still change the verdict afterwards.</p>}
    </form>
  );
}
