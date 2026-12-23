"use client";
// Staff: the question, answer or comment behind a report, opened on request (each opening is logged) and taken off or
// put back with a reason. The member and the record keep the reason, so it is written for them.
import { useState } from "react";
import { staffOps, type ForumKind } from "@/lib/api/staffOps";
import { Id, StaffAction, useStaffList } from "./staffKit";

const KIND: Record<string, ForumKind> = { question: "question", question_post: "post" };
export const isForumReport = (kind: string): boolean => kind in KIND;

export function ReportedText({ reportKind, targetId }: { reportKind: string; targetId: string }) {
  const [open, setOpen] = useState(false);
  const kind = KIND[reportKind];
  if (!kind) return null;
  return open ? <Text kind={kind} id={targetId} onHide={() => setOpen(false)} />
    : <div className="row"><button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Read the reported text</button><span className="small muted">Reading is logged.</span></div>;
}

function Text({ kind, id, onHide }: { kind: ForumKind; id: string; onHide: () => void }) {
  const q = useStaffList(() => staffOps.forumText(kind, id), [kind, id]);
  if (q.off) return <p className="small muted flush" role="status">This text no longer exists.</p>;
  if (q.error || q.refusal) return <p role="alert" className="small flush">{q.refusal ? "Your staff role does not cover this." : "Could not open the text."} <button type="button" className="btn btn-sm btn-ghost" onClick={q.reload}>Try again</button></p>;
  if (!q.data) return <p className="small muted flush" role="status">Opening the text…</p>;
  const t = q.data;
  const removed = t.status === "removed";
  return (
    <div className="stack" role="group" aria-label="Reported text">
      <blockquote className="staff-row-text">{t.title && <strong>{t.title}</strong>}{t.title && t.body && <br />}{t.body}</blockquote>
      <p className="small muted flush">Written by <Id>{t.author_id}</Id>{t.anonymous && " (members see it as anonymous: do not name them)"}{removed && ` · taken off: ${t.removed_reason ?? "no reason kept"}`}</p>
      <div className="row">
        {removed
          ? <StaffAction label="Put back" title="Put this text back?" confirm="Put back" reason maxReason={200} effect={<p>Everyone who could see it before can see it again.</p>}
              run={async (v) => { await staffOps.setForumRemoved(kind, id, false, v.reason!); return "The text is back."; }} onDone={q.reload} />
          : <StaffAction label="Take off" title="Take this text off Agora?" confirm="Take off" danger reason maxReason={200} effect={<p>Members no longer see this {kind === "question" ? "question" : "text"}. It is kept for an appeal and can be put back. The report itself stays open until you decide it.</p>}
              run={async (v) => { await staffOps.setForumRemoved(kind, id, true, v.reason!); return "Taken off."; }} onDone={q.reload} />}
        <button type="button" className="btn btn-sm btn-ghost" onClick={onHide}>Hide the text</button>
      </div>
    </div>
  );
}
