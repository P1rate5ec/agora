"use client";
import { useState, type FormEvent } from "react";
import { overmyshoulder, type HelpRequest, type RatingResult } from "@/lib/api/overmyshoulder";
import { useFeatureOff } from "@/lib/useFeatures";
import { Select } from "@/components/kit/Select";
import { REPORT_REASONS } from "@/lib/api/moderation";
import { message } from "./JoinCall";

const THANKS: Record<NonNullable<RatingResult["thanks"]>, string> = {
  sent: "Your thank-you was sent; it shows on their profile once they accept it.",
  unavailable: "Thank-you notes are not available here yet. Your rating was saved.",
  failed: "The thank-you could not be sent. Your rating was saved.",
};

export function RateForm({ request, onDone }: { request: HelpRequest; onDone: () => void }) {
  const [stars, setStars] = useState("5");
  const [note, setNote] = useState("");
  const [thank, setThank] = useState(false);
  const noThanks = useFeatureOff("assists");
  const [done, setDone] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const asker = request.role === "requester";
  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    try {
      const res = await overmyshoulder.rate(request.id, Number(stars), note.trim(), asker && thank);
      setDone(res.thanks ? THANKS[res.thanks] : "Rating saved.");
      onDone();
    } catch (x) {
      setErr(message(x));
    }
  }
  if (done) return <p role="status" className="small">{done}</p>;
  return (
    <form className="stack" onSubmit={submit} aria-label="Rate the session">
      <div className="field" style={{ maxWidth: 220 }}>
        <label htmlFor={`stars-${request.id}`}>How did it go?</label>
        <Select id={`stars-${request.id}`} value={stars} onChange={setStars}
          options={[["5", "5 - Very good"], ["4", "4 - Good"], ["3", "3 - Fine"], ["2", "2 - Poor"], ["1", "1 - Bad"]]
            .map(([value, label]) => ({ value: value!, label: label! }))} />
      </div>
      <div className="field">
        <label htmlFor={`note-${request.id}`}>Private note (optional)</label>
        <input id={`note-${request.id}`} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
      </div>
      {asker && !noThanks && (
        <label className="check">
          <input type="checkbox" checked={thank} onChange={(e) => setThank(e.target.checked)} />
          <span>Also thank them publicly. It names you and the instrument on their profile; your note stays private.</span>
        </label>
      )}
      <div><button type="submit" className="btn btn-sm btn-primary">Save rating</button></div>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </form>
  );
}

/** For a ping: report the request without learning who sent it. */
export function ReportPing({ id }: { id: string }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<string>(REPORT_REASONS[0]);
  const [details, setDetails] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  if (!open) return <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(true)}>Report</button>;
  if (status === "sent") return <p role="status" className="small">Report sent to the moderators.</p>;
  return (
    <form className="stack" aria-label="Report this request" onSubmit={async (e) => {
      e.preventDefault();
      try {
        await overmyshoulder.report(id, reason, details.trim());
        setStatus("sent");
      } catch (x) {
        setStatus(message(x));
      }
    }}>
      <div className="field" style={{ maxWidth: 260 }}>
        <label htmlFor={`reason-${id}`}>Reason</label>
        <Select id={`reason-${id}`} value={reason} onChange={setReason}
          options={REPORT_REASONS.map((r) => ({ value: r, label: r.replace("_", " ").replace(/^./, (c) => c.toUpperCase()) }))} />
      </div>
      <div className="field">
        <label htmlFor={`details-${id}`}>What happened? (optional)</label>
        <input id={`details-${id}`} value={details} maxLength={1000} onChange={(e) => setDetails(e.target.value)} />
      </div>
      <div className="row">
        <button type="submit" className="btn btn-sm btn-danger">Send report</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      {status && <p role="alert" className="alert alert-error">{status}</p>}
    </form>
  );
}
