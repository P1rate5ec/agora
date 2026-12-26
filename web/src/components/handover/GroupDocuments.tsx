"use client";
import { useState } from "react";
import { downloadMarkdown, handover } from "@/lib/api/handover";
import { useApi } from "@/lib/useApi";
import { GroupPicker } from "@/components/FeatureScreen";
import { ConfirmButton } from "@/components/Confirm";
import { Skeleton, ErrorState, EmptyState } from "@/components/kit";
import { formatDate } from "@/lib/format";
import { DIVIDED, PLAIN_LIST, Problem, Prose, useAction } from "./common";
import { ReportContent } from "@/components/ReportContent";

function Documents({ groupId }: { groupId: string }) {
  const state = useApi(() => handover.groupDocuments(groupId), [groupId]);
  const { error, run } = useAction();
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (state.loading || !state.data) return <Skeleton variant="row" count={2} label="Loading documents" />;
  if (state.data.length === 0) return <EmptyState compact text="No handovers have been filed for this group yet." />;
  return (
    <>
      <Problem text={error} />
      <ul className="stack" style={PLAIN_LIST}>
        {state.data.map((d, i) => (
          <li key={d.id} className="stack" style={DIVIDED(i)}>
            <details>
              <summary><strong>{d.title}</strong>{d.approved_at ? <span className="small muted"> · {formatDate(d.approved_at)}</span> : null}</summary>
              {d.draft_by_ai && <p className="small muted">AI helped write this; the author checked and filed it.</p>}
              <Prose label={d.title} text={d.document} />
              <ReportContent surface="handover:document" id={d.id} what="this document" />
              <div className="row">
                <button type="button" className="btn btn-sm" onClick={() => downloadMarkdown(d.title, d.document)}>Download as Markdown</button>
                {d.can_remove && (
                  <ConfirmButton label="Remove" question="Remove this document from the group?" yesLabel="Yes, remove"
                    onConfirm={async () => { if (await run(() => handover.withdraw(groupId, d.id))) state.reload(); }} />
                )}
              </div>
            </details>
          </li>
        ))}
      </ul>
    </>
  );
}

export function GroupDocuments({ group = "" }: { group?: string }) {
  const [gid, setGid] = useState(group);
  return (
    <section className="card stack" aria-label="Group documents">
      <h2>Filed handovers</h2>
      <GroupPicker value={gid} onChange={setGid} />
      {gid ? <Documents key={gid} groupId={gid} /> : <p className="muted">Choose a group to read what former members left behind.</p>}
    </section>
  );
}
