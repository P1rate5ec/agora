"use client";
import Link from "next/link";
import { useState } from "react";
import { communityLabel, questions, type CommunityStatus, type StaffCommunity } from "@/lib/api/questions";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { PageHeader, timeAgo } from "@/components/ui";
import { errText } from "@/components/questions/parts";

const STATUSES: { id: CommunityStatus; label: string }[] = [
  { id: "pending", label: "Waiting" }, { id: "approved", label: "Live" }, { id: "suspended", label: "Suspended" },
  { id: "rejected", label: "Rejected" },
];
const STEP_UP = "step_up" as const;

/** /questions/review: staff approve, reject or suspend communities. Every decision is staff-audited. */
export default function CommunityReviewPage() {
  const [status, setStatus] = useState<CommunityStatus>("pending");
  const q = useApi(async () => {
    try {
      return (await questions.staffCommunities(status)).items;
    } catch (e) {
      if (needsStaffStepUp(e)) return STEP_UP;
      throw e;
    }
  }, [status]);
  const header = <PageHeader title="Community review" subtitle="Every community is approved by Agora staff before it goes live. Moderators only." />;
  if (q.data === STEP_UP) return <>{header}<StaffStepUp /></>;
  return (
    <div className="stack">
      {header}
      <div className="tabs" role="tablist" aria-label="Status">
        {STATUSES.map((s) => <button key={s.id} role="tab" aria-selected={status === s.id} onClick={() => setStatus(s.id)}>{s.label}</button>)}
      </div>
      {q.error ? <p role="alert" className="alert alert-error">{q.error}</p>
        : !q.data ? <p className="muted">Loading…</p>
        : q.data.length === 0 ? <p className="muted">Nothing here.</p>
        : q.data.map((c) => <ReviewCard key={c.slug} c={c} onDone={q.reload} />)}
    </div>
  );
}

function ReviewCard({ c, onDone }: { c: StaffCommunity; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      onDone();
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    } finally {
      setBusy(false);
    }
  }
  const needsNote = c.status === "approved" || c.status === "suspended";
  return (
    <article className="card stack" aria-label={communityLabel(c.slug)}>
      <div className="spread">
        <h2 className="section-h">{c.name} <span className="muted small">{communityLabel(c.slug)}</span></h2>
        <span className="small muted">Requested by {c.requester_name || "a former member"}{c.created_at && <> · {timeAgo(c.created_at)}</>}</span>
      </div>
      {c.description && <p className="small">{c.description}</p>}
      {c.rules && <details><summary className="small">Rules</summary><p className="small q-body">{c.rules}</p></details>}
      {c.fields.length > 0 && <p className="small muted">Fields: {c.fields.join(", ")}</p>}
      {c.review_note && <p className="small muted">Last note: {c.review_note}</p>}
      <label className="small">Note to the requester{needsNote ? " (required, 10+ characters)" : " (optional)"}
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="row">
        {(c.status === "pending" || c.status === "rejected") && (
          <>
            <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => act(() => questions.reviewCommunity(c.slug, true, note))}>Approve</button>
            {c.status === "pending" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => act(() => questions.reviewCommunity(c.slug, false, note))}>Reject</button>}
          </>
        )}
        {c.status === "approved" && <button type="button" className="btn btn-sm" disabled={busy || note.trim().length < 10} onClick={() => act(() => questions.suspendCommunity(c.slug, true, note))}>Suspend</button>}
        {c.status === "suspended" && <button type="button" className="btn btn-sm" disabled={busy || note.trim().length < 10} onClick={() => act(() => questions.suspendCommunity(c.slug, false, note))}>Lift suspension</button>}
        {c.status === "approved" && <Link className="btn btn-sm btn-ghost" href={`/questions?c=${encodeURIComponent(c.slug)}`}>Open</Link>}
      </div>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </article>
  );
}
