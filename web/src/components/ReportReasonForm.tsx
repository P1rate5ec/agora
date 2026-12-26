"use client";
import { useId, useState, type FormEvent } from "react";
import { Select } from "@/components/kit/Select";
import { REPORT_REASONS, type ReportReason } from "@/lib/api/moderation";
import { REASON_LABELS } from "@/lib/api/safety";
import { useAction } from "@/lib/useAction";

/** Reason and details for the moderators, for screens whose module files the report itself. */
export function ReportReasonForm({ label, onSend, onDone, onCancel, maxDetails = 400 }: {
  label: string; onSend: (reason: ReportReason, details: string) => Promise<unknown>; onDone: () => void; onCancel: () => void; maxDetails?: number;
}) {
  const id = useId();
  const [reason, setReason] = useState<ReportReason>(REPORT_REASONS[0]);
  const [details, setDetails] = useState("");
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await act.run(async () => { await onSend(reason, details.trim()); return true; })) onDone();
  }
  return (
    <form className="stack" onSubmit={submit} aria-label={label}>
      <div className="field">
        <label htmlFor={`${id}-r`}>What is wrong?</label>
        <Select id={`${id}-r`} value={reason} onChange={(v) => setReason(v as ReportReason)} options={REPORT_REASONS.map((r) => ({ value: String(r), label: REASON_LABELS[r] ?? r }))} />
      </div>
      <div className="field">
        <label htmlFor={`${id}-d`}>Details (optional)</label>
        <textarea id={`${id}-d`} rows={3} maxLength={maxDetails} value={details} onChange={(e) => setDetails(e.target.value)} />
      </div>
      <p className="small muted">Agora&apos;s moderators see this. The other person is not told who reported.</p>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary btn-sm" disabled={act.busy}>{act.busy ? "Sending…" : "Send report"}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
