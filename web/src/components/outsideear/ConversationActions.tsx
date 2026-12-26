"use client";
import { useState, type FormEvent } from "react";
import { outsideear, type EarConversation } from "@/lib/api/outsideear";
import { REPORT_REASONS, errText } from "@/lib/outsideear/words";
import { useFeatureOff } from "@/lib/useFeatures";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit";
import { ReportContent } from "@/components/ReportContent";

const PROFILE_MIN = 40;

function useAction(onChange: () => void) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      onChange();
      return true;
    } catch (x) {
      setErr(errText(x));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { err, busy, run, alert: err ? <p role="alert" className="alert alert-error">{err}</p> : null };
}

/** A private thank-you, and the separate, two-sided choice to show it on the adviser's profile. */
export function ThanksBox({ c, onChange }: { c: EarConversation; onChange: () => void }) {
  const a = useAction(onChange);
  const [text, setText] = useState("");
  const [profile, setProfile] = useState(false);
  const [ack, setAck] = useState(false);
  const noThanks = useFeatureOff("assists");
  const adviser = c.you.role === "adviser";
  if (c.thanks) {
    const p = c.thanks.profile;
    return (
      <section className="card stack" aria-label="Thank-you">
        <h2>{adviser ? "They said thank you" : "Your thank-you"}</h2>
        <p className="oe-text">{c.thanks.text}</p>
        <div><ReportContent surface="outsideear:thanks" id={c.thanks.id} what="this thank-you" mine={!adviser} /></div>
        {a.alert}
        {adviser && p === "asked" && (
          <div className="alert stack">
            <p><strong>They offer to put this on your profile.</strong> That would show each of you who the other is: your real names, to each other. If you make the thank-you visible, everyone who can see your profile sees their name too. It does not mention Outside Ear.</p>
            <div className="row">
              <ConfirmButton label="Accept, and show who we are" danger={false} yesLabel="Yes, show both names" question="This cannot be undone: you will each know who the other is."
                onConfirm={async () => { await a.run(() => outsideear.answerProfileThanks(c.id, true)); }} />
              <button type="button" className="btn btn-sm" disabled={a.busy} onClick={() => void a.run(() => outsideear.answerProfileThanks(c.id, false))}>Keep it private</button>
            </div>
            <p className="small muted">They are not told if you keep it private.</p>
          </div>
        )}
        {!adviser && p === "asked" && <p className="small muted">You offered it for their profile. Nothing is shown to anyone unless your adviser agrees.</p>}
        {p === "done" && <p className="small muted">{adviser ? "It is among the thank-yous you received, where you choose if your profile shows it." : "Your adviser agreed. You each know who the other is now."}</p>}
      </section>
    );
  }
  if (adviser) return null;
  async function send(e: FormEvent) {
    e.preventDefault();
    await a.run(() => outsideear.thank(c.id, { text: text.trim(), count_on_profile: profile, reveal_identity_ack: profile && ack }));
  }
  const short = profile && text.trim().length < PROFILE_MIN;
  return (
    <details className="card">
      <summary>Say thank you</summary>
      <form className="stack" onSubmit={send} aria-label="Say thank you">
        <div className="field">
          <label htmlFor="oe-thanks">Your note</label>
          <textarea id="oe-thanks" rows={3} maxLength={1000} required value={text} onChange={(e) => setText(e.target.value)} />
          <span className="hint">Only your adviser sees it, under your name here. You can send one.</span>
        </div>
        {!noThanks && <label className="check"><input type="checkbox" checked={profile} onChange={(e) => { setProfile(e.target.checked); setAck(false); }} /> Also offer it for their Agora profile</label>}
        {profile && (
          <div className="alert alert-warning stack">
            <p><strong>This gives up your anonymity.</strong> If your adviser agrees, they see your real name, and so can everyone who sees the thank-you on their profile, including people you kept out. It cannot be undone.</p>
            <label className="check"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I understand that this shows who I am</label>
            {short && <p className="small">Say what the help was, in at least {PROFILE_MIN} characters. Do not mention Outside Ear or what it was about.</p>}
          </div>
        )}
        {a.alert}
        <div><button className="btn btn-primary" disabled={a.busy || !text.trim() || short || (profile && !ack)}>{a.busy ? "Sending…" : "Send thank-you"}</button></div>
      </form>
    </details>
  );
}

/** Report the other person. Says who sees what, before anything is sent. */
export function ReportBox({ c, onChange }: { c: EarConversation; onChange: () => void }) {
  const a = useAction(onChange);
  const [reason, setReason] = useState("harassment");
  const [note, setNote] = useState("");
  const [attach, setAttach] = useState(false);
  const [end, setEnd] = useState(true);
  const [sent, setSent] = useState(false);
  const open = c.status === "open";
  return (
    <details className="card">
      <summary>Report {c.counterpart.pen_name}</summary>
      {sent ? <p role="status">Thank you. Staff will look at it. {c.counterpart.pen_name} is not told that you reported them.</p> : (
        <form className="stack" aria-label="Report" onSubmit={async (e) => { e.preventDefault(); if (await a.run(() => outsideear.report(c.id, { reason, note: note.trim(), include_messages: attach, close: open && end }))) setSent(true); }}>
          <p className="small">Staff see your reason, your note and, if you attach them, the messages. They do not see who you are.
            {c.you.role === "requester" ? " They do see which account your adviser has." : " The account of the person who asked stays hidden too; an administrator can open it only for a serious reason, such as danger to someone, and that is recorded."}</p>
          <div className="field"><label htmlFor="oe-reason">What is wrong</label><Select id="oe-reason" value={reason} onChange={setReason} options={REPORT_REASONS} /></div>
          {reason === "self_harm" && <p className="alert alert-warning">If someone is in danger now, contact local emergency services yourself if you can. Agora staff may not read this in time.</p>}
          <div className="field"><label htmlFor="oe-note">Note for staff (optional)</label><textarea id="oe-note" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
            <span className="hint">Leave out anything that shows who you are.</span></div>
          <label className="check"><input type="checkbox" checked={attach} onChange={(e) => setAttach(e.target.checked)} /> Attach the messages (yours too). Without them staff often cannot act.</label>
          {open && <label className="check"><input type="checkbox" checked={end} onChange={(e) => setEnd(e.target.checked)} /> End the conversation as well</label>}
          {a.alert}
          <div><button className="btn btn-danger" disabled={a.busy}>{a.busy ? "Sending…" : "Send report"}</button></div>
        </form>
      )}
    </details>
  );
}

export function EndBox({ c, onChange }: { c: EarConversation; onChange: () => void }) {
  const a = useAction(onChange);
  const [avoid, setAvoid] = useState(false);
  return (
    <section className="card stack" aria-label="End the conversation">
      <h2>End the conversation</h2>
      <p className="small">The messages disappear from both screens at once and are erased within a week. {c.counterpart.pen_name} sees only that it is closed. Copy what you want to keep first.</p>
      <label className="check"><input type="checkbox" checked={avoid} onChange={(e) => setAvoid(e.target.checked)} /> Never match me with this person again</label>
      {a.alert}
      <div><ConfirmButton label="End conversation" yesLabel="End it" question="End it for both of you?" onConfirm={async () => { await a.run(() => outsideear.close(c.id, avoid)); }} /></div>
    </section>
  );
}
