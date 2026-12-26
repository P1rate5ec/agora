"use client";
import { useState } from "react";
import { tickles, type CanonEntry, type Branch, type Proposal } from "@/lib/api/tickles";
import { formatDay } from "@/lib/format";
import { AiLabel, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { useAction } from "@/components/settleit/parts";
import { Report } from "./parts";

const CLOSED: Record<string, string> = { threshold: "Joined the canon", outvoted: "Outvoted", expired: "Expired after 14 days",
  superseded: "Another change got there first", withdrawn: "Withdrawn" };

export function proposalKind(p: Proposal, canon: CanonEntry[], branches: Branch[]): string {
  const at = (id: string) => p.entry_position ?? canon.find((c) => c.id === id)?.position;
  if (p.replaces_canon_id) return `Rewrite of entry ${at(p.replaces_canon_id) ?? ""}`.trim();
  if (p.parent_canon_id) return `New branch after entry ${at(p.parent_canon_id) ?? ""}${p.branch_name ? `: ${p.branch_name}` : ""}`;
  if (p.branch_id) return `Continues the branch ${branches.find((b) => b.id === p.branch_id)?.name ?? ""}`.trim();
  return "Next entry of the main line";
}

export function ProposalCard({ p, canon = [], branches = [], reload }: { p: Proposal; canon?: CanonEntry[]; branches?: Branch[]; reload: () => void }) {
  const { run, busy, problem } = useAction(reload);
  const [text, setText] = useState<string | null>(null);
  const vote = (v: "yes" | "no") => (
    <button className={p.my_vote === v ? "btn btn-sm btn-primary" : "btn btn-sm"} type="button" aria-pressed={p.my_vote === v} disabled={busy}
      onClick={() => void run(() => tickles.vote(p.id, p.my_vote === v ? "clear" : v, p.version))}>{p.my_vote === v ? `You voted ${v}` : `Vote ${v}`}</button>
  );
  return (
    <li className="card stack">
      <span className="small muted">{proposalKind(p, canon, branches)} · {p.mine ? "You" : p.proposer_name || "A member"}{p.edited_at ? " · edited" : ""}</span>
      {text === null ? <p className="settle-pre">{p.by_agent && <><AiLabel />{" "}</>}{p.text}</p> : (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void run(() => tickles.editProposal(p.id, text.trim())).then((ok) => ok && setText(null)); }}>
          <textarea aria-label="Your proposal" rows={3} maxLength={2000} required value={text} onChange={(e) => setText(e.target.value)} />
          <span className="small muted">Saving clears the votes already cast: they were for the old words.</span>
          <div className="row"><button type="submit" className="btn btn-sm btn-primary" disabled={busy || !text.trim()}>Save</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setText(null)}>Cancel</button></div>
        </form>
      )}
      <p className="muted small" aria-label="Votes">
        {p.status === "open" ? `${p.yes} of ${p.threshold} yes votes needed` : `${p.yes} yes`} · {p.no} no
        {p.status !== "open" && <> · <StatusTag status={p.status} label={CLOSED[p.close_reason ?? ""] ?? p.status} /></>}
      </p>
      {p.status === "open" && <progress max={p.threshold} value={Math.min(p.yes, p.threshold)} aria-label="Progress to the canon" />}
      {p.status === "open" && p.yes >= p.threshold && p.yes <= p.no && <p className="small muted">A tie does not pass: it needs more yes than no.</p>}
      {p.status === "open" && <p className="small muted">Voting closes {formatDay(p.expires_at)}.</p>}
      {problem}
      <div className="row">
        {p.can_vote && <>{vote("yes")}{vote("no")}</>}
        {p.mine && p.status === "open" && text === null && <>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setText(p.text)}>Edit</button>
          <ConfirmButton label="Withdraw" question="Withdraw this proposal?" yesLabel="Withdraw" onConfirm={async () => { await run(() => tickles.withdraw(p.id)); }} />
        </>}
      </div>
      {!p.mine && <div className="row fx-quiet">
        {p.can_remove && !p.mine && <ConfirmButton label="Remove" question="Remove this proposal?" yesLabel="Remove" onConfirm={async () => { await run(() => tickles.takeDown("proposal", p.id)); }} />}
        <Report target="proposal" id={p.id} what="this proposal" />
      </div>}
    </li>
  );
}
