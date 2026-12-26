"use client";
import Link from "next/link";
import { publishing, type InvitationRow } from "@/lib/api/publishing";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { SectionHeading, StateTag } from "@/components/kit";
import { INVITATION } from "./words";

const OPEN = new Set(["invited", "accepted"]);

function Rows({ rows, label }: { rows: InvitationRow[]; label: string }) {
  return (
    <ul className="pub-card-list" aria-label={label}>
      {rows.map((i) => (
        <li key={i.id} className="card">
          <div className="spread">
            <h3 className="pub-h"><Link href={`/publishing/reviews/${encodeURIComponent(i.id)}`}>{i.manuscript_title}</Link></h3>
            <StateTag tone={i.status === "invited" ? "turn" : "quiet"}>{INVITATION[i.status]}</StateTag>
          </div>
          <p className="small muted">{[i.round > 1 ? `Round ${i.round}` : "", OPEN.has(i.status) && i.due_at ? `Due ${formatDay(i.due_at)}` : "", i.status === "accepted" ? (i.has_draft ? "Draft saved" : "Not started") : "",
            i.anonymous && ["accepted", "submitted"].includes(i.status) ? "You are anonymous" : ""].filter(Boolean).join(" · ") || `Asked ${formatDay(i.created_at)}`}</p>
        </li>
      ))}
    </ul>
  );
}

/** Reviews the member was asked to write: open ones first. */
export function ReviewInbox() {
  const state = useApi(() => publishing.invitations(), []);
  return (
    <Async state={state}>
      {(rows) => {
        if (!rows.length) return <EmptyState k="diagnose" title="Nobody has asked you for a review" text="When authors invite you to review their paper, it shows up here. You can always say no." />;
        const open = rows.filter((r) => OPEN.has(r.status)), past = rows.filter((r) => !OPEN.has(r.status));
        return (
          <div className="stack">
            <SectionHeading>Your turn</SectionHeading>
            {open.length ? <Rows rows={open} label="Open reviews" /> : <p className="muted">Nothing is waiting for you.</p>}
            {past.length > 0 && <><SectionHeading>Earlier</SectionHeading><Rows rows={past} label="Earlier reviews" /></>}
          </div>
        );
      }}
    </Async>
  );
}
