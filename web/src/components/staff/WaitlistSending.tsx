"use client";
// Staff: are the waitlist's confirmation e-mails going out, why not, and the switch to hold them.
import { waitlistAdmin, type WaitlistSendingState } from "@/lib/api/waitlistAdmin";
import { timeAgo } from "@/components/ui";
import { formatAbsolute } from "@/lib/format";
import { StaffAction } from "./staffKit";

const LABEL: Record<WaitlistSendingState["state"], string> = { normal: "Going out", slowed: "Slowed", paused: "Paused", full: "Full: sign-ups refused" };
const WHY: Record<NonNullable<WaitlistSendingState["reason"]>, string> = {
  held_by_staff: "Staff put them on hold. They stay on hold until someone starts them again.",
  refusals: "Too many addresses were refused by mail servers today. That can mean the form is being fed a list of addresses.",
  daily_budget: "Today's limit is used up.",
  hourly_budget: "This hour's limit is used up.",
  relay_trouble: "The mail server is not taking messages. Agora tries again on its own.",
  long_queue: "More people are waiting than this hour's or today's limit covers.",
};

export function WaitlistSending({ s, onDone }: { s: WaitlistSendingState; onDone: () => void }) {
  const held = s.reason === "held_by_staff";
  return (
    <section className="card stack" aria-labelledby="wl-send-h">
      <div className="spread">
        <h2 id="wl-send-h" className="gh">Confirmation e-mails</h2>
        <span className={s.state === "normal" ? "tag tag-accent" : "tag"}>{LABEL[s.state]}</span>
      </div>
      {s.reason && (
        <p role="status" className="flush">{WHY[s.reason]}{s.until ? ` Until ${formatAbsolute(s.until)}.` : ""} Sign-ups are kept in the queue, and the form tells visitors.</p>
      )}
      <ul className="plain" aria-label="Sending">
        <li className="spread"><span>Sent today</span><strong>{s.sent_today} of {s.daily_budget}</strong></li>
        <li className="spread"><span>Sent this hour</span><strong>{s.sent_this_hour} of {s.hourly_budget}</strong></li>
        <li className="spread"><span>Waiting for their message</span><strong>{s.queued} of {s.queue_limit}</strong></li>
        <li className="spread"><span>Refused by mail servers today</span><strong>{s.refused_today}{s.refusals_limit > 0 ? ` of ${s.refusals_limit}` : ""}</strong></li>
      </ul>
      {s.oldest_queued_at && <p className="small muted flush">The oldest one in the queue signed up {timeAgo(s.oldest_queued_at)}. An address that is never confirmed is deleted when its time is up, also while it waits here.</p>}
      <div className="row">
        {held ? (
          <StaffAction label="Start sending again" title="Start the confirmation e-mails again?" confirm="Start sending" reason primary
            effect={<p>The {s.queued} waiting sign-ups get their message, oldest first, within the hourly and daily limits.</p>}
            run={async (v) => { await waitlistAdmin.setHeld(false, v.reason ?? ""); return "Confirmation e-mails are going out again."; }} onDone={onDone} />
        ) : (
          <StaffAction label="Hold e-mails" title="Hold the confirmation e-mails?" confirm="Hold e-mails" reason danger
            effect={<p>No confirmation and no invite goes out until someone starts them again. People can still sign up and wait in the queue; the form tells them.</p>}
            run={async (v) => { await waitlistAdmin.setHeld(true, v.reason ?? ""); return "Waitlist e-mails are on hold."; }} onDone={onDone} />
        )}
      </div>
    </section>
  );
}
