"use client";
// Staff (admins): side effects that gave up after their retries, by kind, with a retry per item where running one
// twice changes nothing; and the two repair jobs. No payload, key or message text ever reaches this screen.
import { useState } from "react";
import { staffaudit, type DeadKind } from "@/lib/api/staffaudit";
import { staffOps, type MailHealth } from "@/lib/api/staffOps";
import { timeAgo } from "@/components/ui";
import { StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList } from "../staffKit";

export function DeliveryOps() {
  const q = useStaffList(staffaudit.deadOutbox);
  const mail = useStaffList(staffOps.mailHealth);
  return (
    <div className="stack">
      <StaffPanel title="E-mail to members" role="admin" state={mail} note="Security notices, notices and digests. Counts and times only: no address or text is shown.">
        {(d) => <MailState d={d} />}
      </StaffPanel>
      <StaffPanel title="Stuck deliveries" role="admin" state={q} isEmpty={(d) => d.total === 0} empty="Nothing is stuck. Every side effect was delivered."
        note="Things Agora had to do elsewhere (notify, update chat or the feed, sign out) that failed ten times. Kinds and counts only: no content is shown.">
        {(d) => <StaffRows label="Stuck deliveries">{d.kinds.map((k) => <Kind key={k.kind} k={k} onDone={q.reload} />)}</StaffRows>}
      </StaffPanel>
      <StaffPanel title="Repair jobs" role="admin" note="Both run on their own every day. Run one by hand after an outage.">
        <StaffRows label="Repair jobs">
          <StaffRow title="Compare with chat and feed" meta="Puts group membership, blocks and first messages back in line with Agora's own records."
            actions={<StaffAction label="Run now" name="Run now: compare with chat and feed" title="Compare with chat and feed now?" confirm="Run now"
              effect={<p>Agora checks every group, block and first message against the chat and feed servers and repairs what differs: members get their group channels back, and people who left a group in Agora are taken out of its channel. This can take a minute.</p>}
              run={async () => { await staffOps.reconcile(); return "The comparison ran. Repairs are being delivered."; }} />} />
          <StaffRow title="Close votes that ended" meta="Counts group votes whose time is up and applies their result."
            actions={<StaffAction label="Run now" name="Run now: close ended votes" title="Close the votes that ended?" confirm="Close votes"
              effect={<p>Every group vote past its end time is counted and closed, and its result takes effect in the group. Votes still running are not touched.</p>}
              run={async () => { await staffOps.closeDueVotes(); return "Votes that had ended are closed."; }} />} />
        </StaffRows>
      </StaffPanel>
    </div>
  );
}

function MailState({ d }: { d: MailHealth }) {
  if (d.relay === "none") {
    return <p role="alert" className="alert alert-error flush">No mail server is set, so Agora cannot e-mail anyone. Waiting e-mail is kept for up to three days{d.retrying > 0 && ` (${d.retrying} waiting)`}. Follow the mail section of the runbook.</p>;
  }
  const notes = (!!d.suppressed || d.sender_identity === false) && (
    <StaffRows label="Notes about e-mail">
      {!!d.suppressed && <StaffRow title={`${d.suppressed} ${d.suppressed === 1 ? "address gets" : "addresses get"} no more mail`} meta="They bounced or a mail was reported as spam. The member sees it in Settings." />}
      {d.sender_identity === false && <StaffRow title="No sender name and postal address set" meta="Anti-spam law asks for both under every notice and digest: AGORA_MAIL_SENDER_NAME and AGORA_MAIL_SENDER_ADDRESS." />}
    </StaffRows>
  );
  if (d.ok) return <><p className="flush">{d.relay === "fake" ? "This is a test server: e-mail is recorded, not sent." : "E-mail is leaving Agora. Nothing is waiting for a retry."}</p>{notes}</>;
  return (
    <>
      <p role="alert" className="alert alert-warning flush">Some e-mail did not go out.</p>
      <StaffRows label="E-mail problems">
        {d.retrying > 0 && <StaffRow title={`${d.retrying} waiting for another try`} meta={d.oldest_retrying_at && <>oldest {timeAgo(d.oldest_retrying_at)}</>} />}
        {d.failed_7d > 0 && <StaffRow title={`${d.failed_7d} given up in the last 7 days`} meta="These are not tried again." />}
        {d.last_error && <StaffRow title={<>Last error: <code>{d.last_error}</code></>} meta={d.last_error_at && timeAgo(d.last_error_at)} />}
      </StaffRows>
      {notes}
    </>
  );
}

function Kind({ k, onDone }: { k: DeadKind; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <StaffRow label={k.kind} title={<code>{k.kind}</code>}
      tags={k.replayable ? <span className="tag">can be retried</span> : <span className="tag tag-accent">by hand only</span>}
      meta={<>{k.dead} stuck{k.oldest_at && <> · oldest {timeAgo(k.oldest_at)}</>}</>}
      actions={<button type="button" className="btn btn-sm btn-ghost" aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} items of ${k.kind}`}
        onClick={() => setOpen(!open)}>{open ? "Hide items" : "Show items"}</button>}>
      {!k.replayable && <p className="small flush">Running this again could send or pay something twice, so it cannot be retried here. Follow the runbook for this kind.</p>}
      {open && <Items kind={k.kind} onDone={onDone} />}
    </StaffRow>
  );
}

function Items({ kind, onDone }: { kind: string; onDone: () => void }) {
  const q = useStaffList(() => staffOps.deadItems(kind), [kind]);
  if (q.error) return <p role="alert" className="small flush">Could not load the items. <button type="button" className="btn btn-sm btn-ghost" onClick={q.reload}>Try again</button></p>;
  if (!q.data) return <p className="small muted flush" role="status">{q.refusal ? "Your staff role does not cover this." : "Loading items…"}</p>;
  return (
    <StaffRows label={`Items of ${kind}`}>
      {q.data.items.map((i) => (
        <StaffRow key={i.id} label={`Item ${i.id}`} title={<code className="small staff-id">{i.id}</code>}
          meta={<>{i.created_at && <>{timeAgo(i.created_at)} · </>}{i.attempts} tries{i.error && <> · <code>{i.error}</code></>}</>}
          actions={q.data?.replayable && (
            <StaffAction label="Retry" name={`Retry item ${i.id}`} title="Retry this delivery?" confirm="Retry"
              effect={<p>Agora puts this one <code>{kind}</code> item back in the queue and tries it again within a minute. If the same action already went through another way, the server refuses.</p>}
              run={async () => { await staffaudit.replay(i.id); return "Back in the queue."; }} onDone={() => { q.reload(); onDone(); }} />
          )} />
      ))}
    </StaffRows>
  );
}
