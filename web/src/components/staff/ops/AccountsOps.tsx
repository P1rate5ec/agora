"use client";
// Staff: accounts that need a push. Set-ups that failed (the member has no chat or feed account yet) and deletions
// that have not finished. Both lists are read by moderators; starting a retry is for admins.
import Link from "next/link";
import { useState } from "react";
import { staffOps, type StaffErasure } from "@/lib/api/staffOps";
import { timeAgo } from "@/components/ui";
import { SegmentedControl } from "@/components/kit";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

export function AccountsOps({ admin }: { admin: boolean }) {
  return (
    <div className="stack">
      <Provisioning admin={admin} />
      <Erasures admin={admin} />
      <p className="small muted flush">One member&apos;s chat and feed state, and a new age check, are in <Link href="/moderation?tab=member">Member tools</Link>.</p>
    </div>
  );
}

const SETUP: Record<string, string> = { ok: "ready", failed: "failed", pending: "waiting", skipped: "not needed", not_linked: "not linked yet", awaiting_age: "waits for the age check" };

function Provisioning({ admin }: { admin: boolean }) {
  const q = useStaffList(staffOps.provisioning);
  return (
    <StaffPanel title="Accounts not set up" state={q} isEmpty={(d) => d.items.length === 0} empty="Every member's chat and feed account is set up."
      note="Members whose chat or feed account could not be made. The server also retries these every 15 minutes."
      actions={admin && !!q.data?.items.length && (
        <StaffAction label="Retry all" title="Retry every account on this list?" confirm="Retry all"
          effect={<p>Agora tries again to make the missing chat and feed accounts of all {q.data.total} members waiting. Accounts that already exist are kept as they are.</p>}
          run={async () => `${(await staffOps.retryAllProvisioning()).retried} accounts retried.`} onDone={q.reload} />
      )}>
      {(d) => (
        <>
          {d.total > d.items.length && <p className="small flush">Showing the oldest {d.items.length} of {d.total}.</p>}
          <StaffRows label="Accounts not set up">
            {d.items.map((r) => (
              <StaffRow key={r.user_id} label={`Member ${r.user_id}`} title={<>Member <Id>{r.user_id}</Id></>}
                meta={<>Chat: {SETUP[r.chat] ?? words(r.chat)} · Feed: {SETUP[r.feed] ?? words(r.feed)} · {r.attempts} {r.attempts === 1 ? "try" : "tries"}
                  {r.last_attempt_at && <>, last {timeAgo(r.last_attempt_at)}</>}{r.error && <> · error <code>{r.error}</code></>}</>}
                actions={admin && (
                  <StaffAction label="Retry" name={`Retry member ${r.user_id}`} title="Retry this account?" confirm="Retry"
                    effect={<p>Agora tries again to make the missing accounts of member <Id>{r.user_id}</Id>. Accounts that already exist are kept.</p>}
                    run={async () => {
                      const out = await staffOps.retryProvisioning(r.user_id);
                      return out.chat === "failed" ? "Tried again, but it failed again. See the error on the list." : "Done. The account is no longer waiting.";
                    }} onDone={q.reload} />
                )} />
            ))}
          </StaffRows>
        </>
      )}
    </StaffPanel>
  );
}

function Erasures({ admin }: { admin: boolean }) {
  const [show, setShow] = useState<"in_progress" | "complete">("in_progress");
  const q = useStaffList(() => staffOps.erasures(show), [show]);
  return (
    <StaffPanel title="Account deletions" state={q} isEmpty={(d) => d.length === 0}
      empty={show === "complete" ? "No finished deletions." : "No deletion is unfinished."}
      note="A deletion counts as done only when every step is. Unfinished steps are also retried every 15 minutes."
      filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)}
        options={[{ value: "in_progress", label: "Unfinished" }, { value: "complete", label: "Finished" }]} />}>
      {(d) => <StaffRows label="Account deletions">{d.map((x) => <Erasure key={x.erasure_id} x={x} admin={admin} onDone={q.reload} />)}</StaffRows>}
    </StaffPanel>
  );
}

function Erasure({ x, admin, onDone }: { x: StaffErasure; admin: boolean; onDone: () => void }) {
  const left = x.steps.filter((s) => s.status !== "done" && s.status !== "skipped");
  return (
    <StaffRow label={`Deletion of member ${x.user_id}`} title={<>Member <Id>{x.user_id}</Id></>}
      tags={<span className={x.phase === "deleting_with_errors" ? "tag tag-accent" : "tag"}>{x.phase === "complete" ? "finished" : x.phase === "deleting" ? "running" : "has errors"}</span>}
      meta={<>{x.steps_done} of {x.steps_total} steps done · asked for {timeAgo(x.requested_at)}{x.completed_at && <> · finished {timeAgo(x.completed_at)}</>} · started by {words(x.source)}</>}
      actions={admin && x.status !== "complete" && (
        <StaffAction label="Retry steps" name={`Retry steps of the deletion of member ${x.user_id}`} title="Retry the unfinished steps?" confirm="Retry steps"
          effect={<><p>Agora runs the {left.length} unfinished {left.length === 1 ? "step" : "steps"} of this deletion again. Steps that are done are not repeated.</p>
            <p>This deletes the rest of the member&apos;s data for good. The member asked for it (or their account was removed), and it cannot be stopped here.</p></>}
          run={async () => {
            const out = await staffOps.retryErasure(x.erasure_id);
            return out.status === "complete" ? "The deletion is finished." : `${out.steps_done} of ${out.steps_total} steps are done. The rest is running or still failing.`;
          }} onDone={onDone} />
      )}>
      {left.length > 0 && (
        <details>
          <summary className="small">{left.length} unfinished {left.length === 1 ? "step" : "steps"}</summary>
          <ul className="small">
            {left.map((s) => <li key={s.step}><code>{s.step}</code>: {words(s.outbox_status === "dead" ? "gave up" : s.status)}
              {(s.outbox_error || s.error) && <> · <code>{s.outbox_error || s.error}</code></>}</li>)}
          </ul>
        </details>
      )}
    </StaffRow>
  );
}
