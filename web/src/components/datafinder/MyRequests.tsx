"use client";
import Link from "next/link";
import { useState } from "react";
import { datafinder, type RequestStatus } from "@/lib/api/datafinder";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { When } from "@/lib/format/When";
import { Dataset } from "./Search";

export const REQUEST_LABELS: Record<RequestStatus, string> = {
  pending: "Waiting", revealed: "Agreed", declined: "Declined", withdrawn: "Withdrawn", expired: "No answer", closed: "Closed",
};

export function MyRequests({ onSearch }: { onSearch: () => void }) {
  const list = useApi(() => datafinder.mine(), []);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="stack">
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
        emptyState={<EmptyState k="search" title="No requests yet" text="Search for data, then ask the group that holds it." actions={[{ label: "Search", onClick: onSearch }]} />}>
        {(rows) => (
          <ul className="stack so-list" aria-label="My requests">
            {rows.map((r) => (
              <li key={r.id} className="card stack">
                {r.dataset && <Dataset d={r.dataset} />}
                <div className="row small muted"><StatusTag status={r.status} label={REQUEST_LABELS[r.status]} /><When at={r.created_at} /></div>
                {r.message && <p className="small so-text">{r.message}</p>}
                {r.group && (
                  <div className="row">
                    <span>Held by <Link href={`/chats/${encodeURIComponent(r.group.id)}`}><strong>{r.group.name}</strong></Link></span>
                    {r.conversation_group_id && <Link className="btn btn-sm btn-primary" href={`/chats/${encodeURIComponent(r.conversation_group_id)}`}>Open conversation</Link>}
                  </div>
                )}
                {r.can_withdraw && (
                  <div><ConfirmButton label="Withdraw" question="Withdraw this request?" yesLabel="Withdraw" onConfirm={async () => {
                    setError(null);
                    try { await datafinder.withdraw(r.id); } catch (x) { setError(x instanceof Error ? x.message : "Could not withdraw."); }
                    list.reload();
                  }} /></div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Async>
    </div>
  );
}
