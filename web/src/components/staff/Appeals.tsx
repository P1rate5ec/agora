"use client";
// Staff: appeals members filed against moderator actions (their side is Settings > Account status). A different
// moderator than the one who acted decides; the server refuses otherwise and every view and decision is written to
// the staff audit trail.
import { useState } from "react";
import { moderation, type StaffAppeal } from "@/lib/api/moderation";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { EmptyState, ErrorState, Skeleton, toast } from "@/components/kit";

function plain(e: unknown): string {
  const m = e instanceof ApiError ? e.message : "";
  if (/another moderator must decide|your own appeal/i.test(m)) return "Another moderator must decide this one: you took or proposed the action it is about.";
  if (/already decided/i.test(m)) return "Someone already decided this appeal. Reload the list.";
  return "Could not save the decision. Try again.";
}

export function Appeals() {
  const q = useApi(() => moderation.appeals());
  if (q.error) return <ErrorState message="Could not load appeals." onRetry={q.reload} />;
  if (q.loading || !q.data) return <Skeleton variant="card" count={2} label="Loading appeals" />;
  if (q.data.length === 0) return <EmptyState glyph="protect" title="No open appeals" text="When a member appeals a moderator decision, it shows here." />;
  return (
    <ul className="plain stack" aria-label="Open appeals">
      {q.data.map((a) => <li key={a.id}><AppealCard appeal={a} onDone={() => q.setData((cur) => (cur ?? []).filter((x) => x.id !== a.id))} /></li>)}
    </ul>
  );
}

function AppealCard({ appeal: a, onDone }: { appeal: StaffAppeal; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"keep" | "reverse" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function decide(overturn: boolean) {
    if (!note.trim()) {
      setErr("Write a short reason first. The member reads it with the decision.");
      return;
    }
    setBusy(overturn ? "reverse" : "keep");
    setErr(null);
    try {
      await moderation.decideAppeal(a.id, overturn, note.trim());
      toast({ message: overturn ? "Decision reversed. The member was told." : "Decision kept. The member was told.", tone: "success" });
      onDone();
    } catch (e) {
      if (needsStaffStepUp(e)) setStepUp(true);
      else setErr(plain(e));
    } finally {
      setBusy(null);
    }
  }
  const noteId = `appeal-note-${a.id}`;
  return (
    <article className="card stack" aria-label={`Appeal ${a.id}`}>
      <div className="row"><span className="tag">appeal</span><span className="small muted">member <code>{a.user_id}</code> · action <code>{a.action_id}</code></span></div>
      {a.text ? <blockquote className="small" style={{ margin: 0 }}>{a.text}</blockquote> : <p className="small muted" style={{ margin: 0 }}>The member wrote no explanation.</p>}
      <div className="field">
        <label htmlFor={noteId}>Reason for your decision (the member sees this)</label>
        <textarea id={noteId} rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
      {stepUp && <StaffStepUp />}
      {err && <p role="alert" className="alert alert-error" style={{ margin: 0 }}>{err}</p>}
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={busy !== null} onClick={() => void decide(false)}>{busy === "keep" ? "Saving…" : "Keep the decision"}</button>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy !== null} onClick={() => void decide(true)}>{busy === "reverse" ? "Saving…" : "Reverse the decision"}</button>
      </div>
    </article>
  );
}
