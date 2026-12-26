"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { secondopinion, type Escalation } from "@/lib/api/secondopinion";
import { groups } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { Select, SwitchRow } from "@/components/kit";
import { ownGroups } from "@/components/datafinder/ownGroups";

const LIMITS = [
  { value: "0", label: "No rush (experts have a day)" }, { value: "60", label: "Within 1 hour" },
  { value: "240", label: "Within 4 hours" }, { value: "4320", label: "Within 3 days" }, { value: "10080", label: "Within a week" },
];

export interface AskContext { contextKind: string; contextId?: string; groupId?: string }

/** Ask teammates first, then verified experts. Free; no price is ever offered here. */
export function AskForm({ context, initialQuestion = "", onSent, onCancel }: {
  context: AskContext; initialQuestion?: string; onSent: (e: Escalation) => void; onCancel?: () => void;
}) {
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const teams = ownGroups(mine.data ?? []);
  const [question, setQuestion] = useState(initialQuestion);
  const [groupId, setGroupId] = useState(context.groupId ?? "");
  const [limit, setLimit] = useState("0");
  const [institution, setInstitution] = useState("");
  const [confidential, setConfidential] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!question.trim()) { setError("Write your question first."); return; }
    setBusy(true);
    setError(null);
    try {
      onSent(await secondopinion.escalate({
        question: question.trim(), context_kind: context.contextKind, context_id: context.contextId,
        group_id: groupId || undefined, deadline_minutes: Number(limit) || undefined, confidential,
        exclude_institutions: institution.trim() ? [institution.trim()] : undefined,
      }));
    } catch (x) {
      setError(x instanceof Error ? x.message : "Could not send your question.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="stack" aria-label="Ask for a second opinion" noValidate>
      <p className="small muted">A person answers, not an AI. Teammates are asked first, then verified experts. It is free.</p>
      <div className="field">
        <label htmlFor="so-q">Your question</label>
        <textarea id="so-q" rows={5} maxLength={8000} required value={question} onChange={(e) => setQuestion(e.target.value)} />
      </div>
      {!context.groupId && teams.length > 0 && (
        <div className="field">
          <label htmlFor="so-g">Ask teammates from</label>
          <Select id="so-g" value={groupId} onChange={setGroupId}
            options={[{ value: "", label: "All my groups" }, ...teams.map((g) => ({ value: g.id, label: g.name }))]} />
        </div>
      )}
      <div className="field">
        <label htmlFor="so-t">When do you need it?</label>
        <Select id="so-t" value={limit} onChange={setLimit} options={LIMITS} />
      </div>
      <SwitchRow label="Keep it confidential" hint="People see only that you have a question until they promise to keep it private."
        checked={confidential} onChange={(e) => setConfidential(e.target.checked)} />
      <div className="field">
        <label htmlFor="so-i">Do not ask experts at (optional)</label>
        <input id="so-i" type="text" maxLength={300} value={institution} onChange={(e) => setInstitution(e.target.value)}
          aria-describedby="so-i-hint" />
        <span id="so-i-hint" className="hint">For example a competing lab&rsquo;s institution. Your co-authors and your own institution are left out already.</span>
      </div>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send question"}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

/** What to say once a question is sent; honest when nobody could be asked. */
export function Sent({ esc }: { esc: Escalation }) {
  const href = `/second-opinion/${encodeURIComponent(esc.id)}`;
  return (
    <div className="stack" role="status">
      <p>{esc.state === "expired"
        ? "No one was available for this question right now."
        : "Sent. You will be notified when someone takes it."}</p>
      <div className="row"><Link className="btn btn-primary" href={href}>{esc.state === "expired" ? "See what you can do" : "Follow it"}</Link></div>
    </div>
  );
}
