"use client";
import { useState } from "react";
import "@/styles/settle.css";
import { tickles, type Target, type TickleKind } from "@/lib/api/tickles";
import { Select } from "@/components/kit/Select";
import { useAction } from "@/components/settleit/parts";

export const KINDS: Record<TickleKind, string> = { hypothetical: "Hypothetical", worldbuilding: "World-building", scifi_real: "Is sci-fi becoming real?" };
const REASONS = [["spam", "Spam"], ["harassment", "Harassment"], ["hate", "Hate"], ["sexual", "Sexual content"], ["violence", "Violence"], ["other", "Something else"]] as const;

export function Report({ target, id, what }: { target: Target; id: string; what: string }) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  const [reason, setReason] = useState("other");
  const [details, setDetails] = useState("");
  const { run, busy, problem } = useAction(() => setSent(true));
  if (sent) return <span className="small muted" role="status">Reported. Moderators will look.</span>;
  if (!open) return <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(true)} aria-label={`Report ${what}`}>Report</button>;
  return (
    <form className="stack" style={{ width: "100%" }} aria-label={`Report ${what}`} onSubmit={(e) => { e.preventDefault(); void run(() => tickles.report(target, id, reason, details.trim())); }}>
      <Select aria-label="Reason" value={reason} onChange={setReason} options={REASONS.map(([value, label]) => ({ value, label }))} />
      <input aria-label="Details (optional)" placeholder="Details (optional)" maxLength={500} value={details} onChange={(e) => setDetails(e.target.value)} />
      {problem}
      <div className="row"><button type="submit" className="btn btn-sm btn-danger" disabled={busy}>Send report</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  );
}
