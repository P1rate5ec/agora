"use client";
import Link from "next/link";
import { useState } from "react";
import { datafinder, type RequestStatus } from "@/lib/api/datafinder";
import { ShowMore, usePaged } from "@/lib/usePaged";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { errText, GroupLine, PlainText } from "@/components/discovery/parts";
import { When } from "@/lib/format/When";
import { Dataset } from "./Search";

export const REQUEST_LABELS: Record<RequestStatus, string> = {
  pending: "Waiting", revealed: "Agreed", declined: "Declined", withdrawn: "Withdrawn", expired: "No answer", closed: "Closed",
};
const WHAT_NOW: Partial<Record<RequestStatus, string>> = {
  pending: "We tell you when they answer. They do not know who you are.",
  declined: "The group said no. They were not told who you are.",
  expired: "Nobody answered in time. You can search again.",
};

export function MyRequests({ onSearch }: { onSearch: () => void }) {
  const list = usePaged(datafinder.mine, [], (r) => r.id);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="stack">
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <Async state={list} skeletonCount={3} empty={(d) => d.length === 0}
        emptyState={<EmptyState k="search" title="No requests yet" text="Search for data, then ask the group that holds it." actions={[{ label: "Search", onClick: onSearch }]} />}>
        {(rows) => (
          <><ul className="mp-list" aria-label="My requests">
            {rows.map((r) => (
              <li key={r.id} className="card mp-card">
                <Dataset d={r.dataset} status={<StatusTag status={r.status} label={REQUEST_LABELS[r.status]} />} />
                <p className="mp-meta">You asked <When at={r.created_at} /></p>
                <PlainText text={r.message} clamp />
                {WHAT_NOW[r.status] && <p className="small muted">{WHAT_NOW[r.status]}</p>}
                {r.group && <GroupLine name={r.group.name}>holds this data and agreed to talk</GroupLine>}
                {r.conversation_group_id && (
                  <div className="mp-acts"><Link className="btn btn-sm btn-primary" href={`/chats/${encodeURIComponent(r.conversation_group_id)}`}>Open conversation</Link></div>
                )}
                {r.can_withdraw && (
                  <div><ConfirmButton label="Withdraw" question="Withdraw this request? If you ask again, they are not told a second time." yesLabel="Withdraw" onConfirm={async () => {
                    setError(null);
                    try { await datafinder.withdraw(r.id); } catch (x) { setError(errText(x)); }
                    list.reload();
                  }} /></div>
                )}
              </li>
            ))}
          </ul><ShowMore list={list} /></>
        )}
      </Async>
    </div>
  );
}
