"use client";
import { useState } from "react";
import { coldread, type Invitation, type Read } from "@/lib/api/coldread";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, SwitchRow, toast } from "@/components/kit";
import { Async, EmptyState } from "@/components/ui";
import { formatClock, formatDate } from "@/lib/format";
import { Reader } from "./Reader";

/** Reading for others: my invitations, the 60 seconds, and whether I am asked at all. */
export function ReadTab() {
  const me = useApi(() => coldread.me(), []);
  const inv = useApi(() => coldread.invitations(), []);
  const [read, setRead] = useState<Read | null>(null);
  const act = useAction();
  const open = async (fn: () => Promise<Read>) => {
    const r = await act.run(fn);
    if (r) setRead(r);
    else inv.reload();  // it may have expired meanwhile
  };
  const finish = (said: string) => {
    setRead(null);
    toast(said);
    inv.reload();
    me.reload();
  };
  if (read) return <Reader key={read.assignment_id} read={read} onDone={finish} />;
  return (
    <div className="stack">
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <Async state={inv} skeleton="row" empty={(l) => l.length === 0}
        emptyState={<EmptyState k="read" title="Nothing to read right now" text={me.data && !me.data.volunteer ? "Say below that you would like to read, and invitations show up here." : "We will tell you when someone needs a reader."} />}>
        {(list) => (
          <div className="stack">
            {list.map((a) => <InviteCard key={a.assignment_id} a={a} busy={act.busy} left={me.data?.reads_left_today}
              onOpen={() => open(() => (a.status === "opened" ? coldread.current(a.assignment_id) : coldread.open(a.assignment_id)))}
              onDecline={async () => { if (await act.run(async () => { await coldread.decline(a.assignment_id); return true; })) inv.reload(); }} />)}
          </div>
        )}
      </Async>
      <Async state={me} skeleton="row" skeletonCount={1}>
        {(m) => (
          <section className="card stack" aria-label="Reading for others">
            <SwitchRow label="Ask me to read abstracts" hint="Now and then, one minute each. You never learn whose it is, and they never learn it was you." checked={m.volunteer} disabled={act.busy}
              onChange={async (e) => {
                const active = e.target.checked;
                if (await act.run(async () => { await coldread.volunteer(active); return true; })) { me.setData({ ...m, volunteer: active }); inv.reload(); }
              }} />
            <p className="small">
              {m.reads_given > 0 && <>You have read <strong>{m.reads_given}</strong>{m.helpful_reads > 0 && <>, and <strong>{m.helpful_reads}</strong> helped an author</>}. </>}
              Your next abstract gets <strong>{m.readers_next} readers</strong>{m.readers_next < 5 ? ". Each one you read adds another, up to 5." : ", the most there is."}
            </p>
          </section>
        )}
      </Async>
    </div>
  );
}

function InviteCard({ a, busy, left, onOpen, onDecline }: { a: Invitation; busy: boolean; left: number | undefined; onOpen: () => Promise<void>; onDecline: () => Promise<void> }) {
  if (a.status === "opened") {
    const reading = (a.seconds_left ?? 0) > 0;
    return (
      <article className="card stack">
        <CardTitle as="h2">{reading ? "You are in the middle of a read" : "Tell the author what you understood"}</CardTitle>
        <p className="small muted">{reading ? "The clock is still running." : `Your minute is over. You can answer until ${a.answer_deadline ? formatClock(a.answer_deadline) : "30 minutes after opening"}.`}</p>
        <div className="row">
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void onOpen()}>{reading ? "Go on reading" : "Answer the four questions"}</button>
          <ConfirmButton label="Leave it" question="Leave without answering?" yesLabel="Leave" onConfirm={onDecline} />
        </div>
      </article>
    );
  }
  return (
    <article className="card stack">
      <CardTitle as="h2">Someone needs a fresh pair of eyes</CardTitle>
      <p className="small muted">You see an unpublished abstract once, for 60 seconds. Then it is gone, and you answer four short questions from memory. It is shared in confidence: please do not copy or discuss it.</p>
      {a.expires_at && <p className="small muted">Open until {formatDate(a.expires_at)}</p>}
      {left === 0 && <p className="small">You have read enough for today. This one waits until tomorrow.</p>}
      <div className="row">
        <ConfirmButton label="Read it now" danger={false} className="btn-sm btn-primary" disabled={busy || left === 0} question="The 60 seconds start right away, and you can open it only once." yesLabel="Start" onConfirm={onOpen} />
        <ConfirmButton label="No thanks" danger={false} className="btn-sm btn-ghost" question="Pass this one to someone else?" yesLabel="Pass it on" onConfirm={onDecline} />
      </div>
    </article>
  );
}
