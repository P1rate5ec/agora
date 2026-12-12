"use client";
import Link from "next/link";
import { useState } from "react";
import { communityLabel, questions, type StaffCommunity, type StaffQueue } from "@/lib/api/questions";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { PageHeader, timeAgo } from "@/components/ui";
import { errText } from "@/components/questions/parts";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, ErrorState, Skeleton, Tabs, TabPanel, toast } from "@/components/kit";

const STATUSES: { id: StaffQueue; label: string }[] = [
  { id: "pending", label: "Waiting" }, { id: "edits", label: "Edits" }, { id: "approved", label: "Live" },
  { id: "suspended", label: "Suspended" }, { id: "rejected", label: "Rejected" },
];
const STEP_UP = "step_up" as const;
const EMPTY: Record<StaffQueue, string> = {
  pending: "No requests waiting", edits: "No edits waiting", approved: "No live communities", suspended: "Nothing suspended",
  rejected: "Nothing rejected",
};

/** /questions/review: staff approve, reject or suspend communities. Every decision is staff-audited. */
export default function CommunityReviewPage() {
  const [status, setStatus] = useState<StaffQueue>("pending");
  const q = useApi(async () => {
    try {
      return (await questions.staffCommunities(status)).items;
    } catch (e) {
      if (needsStaffStepUp(e)) return STEP_UP;
      throw e;
    }
  }, [status]);
  const header = <PageHeader title="Community review" topBarTitle="Review"
    subtitle="Staff only. Every community is approved by Agora staff before it goes live; each decision is audited." />;
  if (q.data === STEP_UP) return <>{header}<StaffStepUp /></>;
  return (
    <div className="q-review">
      {header}
      <p className="q-staff-note small"><span className="q-role">staff</span> This queue is for Agora staff. Community admins manage their own community from its Manage page.</p>
      <Tabs base="qreview" label="Status" sticky items={STATUSES} value={status} onChange={(id) => setStatus(id as StaffQueue)} />
      <TabPanel base="qreview" id={status} className="q-review-list">
        {q.error ? <ErrorState message={q.error} onRetry={q.reload} />
          : !q.data ? <Skeleton variant="card" count={3} label="Loading requests" />
          : q.data.length === 0 ? <EmptyState glyph="judge" title={EMPTY[status]} text="Switch tabs to see other decisions." />
          : q.data.map((c) => (status === "edits" ? <EditReviewCard key={c.slug} c={c} onDone={q.reload} />
            : <ReviewCard key={c.slug} c={c} onDone={q.reload} />))}
      </TabPanel>
    </div>
  );
}

function useAct(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>, done: string) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      toast({ message: done, tone: "success" });
      onDone();
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return { busy, err, act };
}

const EDIT_FIELDS = [["name", "Name"], ["description", "Description"], ["rules", "Rules"]] as const;

/** "Edits" tab: an approved community's admins changed its name, description or rules; the live text stays until
 * staff accept the change (audit P2-8). Shows live and proposed text side by side. */
function EditReviewCard({ c, onDone }: { c: StaffCommunity; onDone: () => void }) {
  const [note, setNote] = useState("");
  const { busy, err, act } = useAct(onDone);
  const edit = c.pending_edit ?? {};
  return (
    <article className="q-review-card" aria-label={`Edit to ${communityLabel(c.slug)}`}>
      <header className="q-review-head">
        <span className="q-community">{communityLabel(c.slug)}</span>
        <h2 className="q-review-name">{c.name}</h2>
        <span className="small muted">Change proposed by its admins{edit.at && <> · {timeAgo(edit.at)}</>}</span>
      </header>
      <dl className="q-edit-diff">
        {EDIT_FIELDS.filter(([k]) => edit[k] !== undefined).map(([k, label]) => (
          <div key={k} className="q-edit-row">
            <dt className="q-label">{label}</dt>
            <dd><span className="small muted">Live</span><p className="small q-body">{c[k] || "(empty)"}</p></dd>
            <dd><span className="small muted">Proposed</span><p className="small q-body">{edit[k] || "(empty)"}</p></dd>
          </div>
        ))}
      </dl>
      <label className="field small">Note to the admins (optional)
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="q-review-acts">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy}
          onClick={() => act(() => questions.reviewCommunityEdit(c.slug, true, note), "Change accepted. It is live now.")}>Accept change</button>
        <ConfirmButton label="Turn down" question={`Turn down the change to ${communityLabel(c.slug)}? The live text stays.`} yesLabel="Turn down"
          disabled={busy} onConfirm={() => act(() => questions.reviewCommunityEdit(c.slug, false, note), "Turned down. The admins are told.")} />
      </div>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </article>
  );
}

function ReviewCard({ c, onDone }: { c: StaffCommunity; onDone: () => void }) {
  const [note, setNote] = useState("");
  const { busy, err, act } = useAct(onDone);
  const needsNote = c.status === "approved" || c.status === "suspended";
  return (
    <article className="q-review-card" aria-label={communityLabel(c.slug)}>
      <header className="q-review-head">
        <span className="q-community">{communityLabel(c.slug)}</span>
        <h2 className="q-review-name">{c.name}</h2>
        <span className="small muted">Requested by {c.requester_name || "a former member"}{c.created_at && <> · {timeAgo(c.created_at)}</>}</span>
      </header>
      {c.description && <p className="small">{c.description}</p>}
      {c.rules && <details><summary className="small">Rules</summary><p className="small q-body">{c.rules}</p></details>}
      {c.fields.length > 0 && <p className="small muted">Fields: {c.fields.join(", ")}</p>}
      {c.review_note && <p className="small muted">Last note: {c.review_note}</p>}
      <label className="field small">Note to the requester{needsNote ? " (required, 10+ characters)" : " (optional)"}
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="q-review-acts">
        {(c.status === "pending" || c.status === "rejected") && (
          <>
            <button type="button" className="btn btn-sm btn-primary" disabled={busy}
              onClick={() => act(() => questions.reviewCommunity(c.slug, true, note), `${communityLabel(c.slug)} is live.`)}>Approve</button>
            {c.status === "pending" && (
              <ConfirmButton label="Reject" question={`Reject ${communityLabel(c.slug)}?`} yesLabel="Reject" disabled={busy}
                onConfirm={() => act(() => questions.reviewCommunity(c.slug, false, note), "Rejected. The requester is told.")} />
            )}
          </>
        )}
        {c.status === "approved" && (
          <ConfirmButton label="Suspend" question={`Suspend ${communityLabel(c.slug)}? Members can no longer post in it.`} yesLabel="Suspend"
            disabled={busy || note.trim().length < 10}
            onConfirm={() => act(() => questions.suspendCommunity(c.slug, true, note), "Suspended.")} />
        )}
        {c.status === "suspended" && <button type="button" className="btn btn-sm" disabled={busy || note.trim().length < 10}
          onClick={() => act(() => questions.suspendCommunity(c.slug, false, note), "Suspension lifted.")}>Lift suspension</button>}
        {c.status === "approved" && <Link className="btn btn-sm btn-ghost" href={`/questions?c=${encodeURIComponent(c.slug)}`}>Open</Link>}
      </div>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </article>
  );
}
