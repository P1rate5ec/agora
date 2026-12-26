"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ConfirmButton } from "@/components/Confirm";
import { toast } from "@/components/kit";
import { ifwevanish, type Deposit } from "@/lib/api/ifwevanish";
import { Field, Problem, useAct } from "./parts";
import { day, plural } from "./words";

/** A longer text with a clear "what happens then", used for reports and answers. */
function TextAction({ open: label, title, what, field, send, onSend }: {
  open: string; title: string; what: string; field: string; send: string; onSend: (text: string) => Promise<Deposit | undefined>;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  if (!open) return <div><button type="button" className="btn" onClick={() => setOpen(true)}>{label}</button></div>;
  return (
    <form className="stack" aria-label={title} onSubmit={async (e) => {
      e.preventDefault();
      if (!text.trim()) return;
      setBusy(true);
      const ok = await onSend(text.trim());
      setBusy(false);
      if (ok) setOpen(false);
    }}>
      <h3 style={{ margin: 0 }}>{title}</h3>
      <p style={{ margin: 0 }}>{what}</p>
      <Field label={field}>{(p) => <textarea {...p} rows={4} maxLength={2000} required value={text} onChange={(e) => setText(e.target.value)} />}</Field>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>{busy ? "Sending…" : send}</button>
        <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}

const LEAVE = {
  agent: { label: "Step down as release agent", ask: "Step down? Your key piece is deleted and the depositor is told." },
  arbiter: { label: "Step down as arbiter", ask: "Step down? A breach report of yours ends, and the depositor is told." },
  beneficiary: { label: "I do not want to receive this", ask: "Take your name off? Only the depositor can put it back." },
} as const;

/** Reporting, answering and leaving: the less frequent things, each with its consequence spelled out. */
export function Report({ d, onChange }: { d: Deposit; onChange: (d: Deposit) => void }) {
  const router = useRouter();
  const { err, act, busy } = useAct();
  const can = (x: Deposit["can"][number]) => d.can.includes(x);
  async function run(fn: () => Promise<Deposit>, done: string) {
    const n = await act(fn);
    if (n) { onChange(n); toast(done); }
    return n;
  }
  async function leave(role: keyof typeof LEAVE) {
    if (await act(() => ifwevanish.leave(d.id, role))) { toast("Your name was taken off."); router.push("/if-we-vanish"); }
  }
  const window = `${d.depositor_name} is told at once and has ${plural(d.challenge_days, "day")} to answer.`;
  const parts = can("leave") ? (["agent", "arbiter", "beneficiary"] as const).filter((r) => d.your_roles.includes(r)) : [];
  if (!parts.length && !["report_gone", "report_breach", "answer_breach", "withdraw_breach"].some((x) => can(x as Deposit["can"][number]))) return null;
  return (
    <section className="card stack" aria-label="Your options">
      <h2>Your options</h2>
      {can("answer_breach") && (
        <TextAction open="Answer the report" title="Answer the breach report" field="Your answer" send="Send answer"
          what="The arbiter and the release agents read your answer before they decide. The arbiter can withdraw the report." onSend={(t) => run(() => ifwevanish.answerBreach(d.id, t), "Answer sent.")} />
      )}
      {can("report_gone") && (
        <TextAction open={`Report that ${d.depositor_name} is gone`} title={`Report that ${d.depositor_name} is gone`} field="What you know"
          send="Start the release process" what={`This starts the release process. ${window} If anyone there checks in, it stops.`}
          onSend={(t) => run(() => ifwevanish.reportGone(d.id, t), "The release process started.")} />
      )}
      {can("report_breach") && (
        <TextAction open="Report a breach" title="Report a breach of the agreement" field="What happened" send="Start the release process"
          what={`This starts the release process. ${window} A check-in does not stop it: only you can withdraw it.`}
          onSend={(t) => run(() => ifwevanish.reportBreach(d.id, t), "The release process started.")} />
      )}
      {can("withdraw_breach") && (
        <div><ConfirmButton className="" danger={false} label="Withdraw the breach report" question="Withdraw it? The release process stops." yesLabel="Withdraw"
          onConfirm={async () => { await run(() => ifwevanish.withdrawBreach(d.id), `Withdrawn on ${day(new Date().toISOString())}.`); }} /></div>
      )}
      {parts.map((r) => <div key={r}><ConfirmButton label={LEAVE[r].label} question={LEAVE[r].ask} yesLabel="Yes, take my name off" disabled={busy} onConfirm={() => leave(r)} /></div>)}
      <Problem text={err} />
    </section>
  );
}
