"use client";
// The "More" sheets of a question page: member actions (share, edit, close, delete, report) first, then the community
// admin tools, clearly apart. Report opens in the same sheet.
import { useState, type ReactNode } from "react";
import { questions, type Post, type QuestionFull } from "@/lib/api/questions";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, toast } from "@/components/kit";
import { ReportForm } from "./parts";
import { ModTools } from "./ModTools";

/** Share the link through the device's share sheet when there is one, else copy it. Nothing else is sent anywhere. */
export async function shareLink(path: string, title: string): Promise<void> {
  const url = `${window.location.origin}${path}`;
  try {
    if (typeof navigator.share === "function" && window.matchMedia?.("(pointer: coarse)").matches) {
      await navigator.share({ title, url });
      return;
    }
    await navigator.clipboard.writeText(url);
    toast({ message: "Link copied. Only Agora members can open it.", tone: "success" });
  } catch (e) {
    if (e instanceof Error && e.name === "AbortError") return;
    toast({ message: "Could not copy the link.", tone: "error" });
  }
}

function Item({ children, onClick, danger }: { children: ReactNode; onClick: () => void; danger?: boolean }) {
  return <button type="button" className={`q-sheet-item press${danger ? " is-danger" : ""}`} onClick={onClick}>{children}</button>;
}

/** More actions for the question (post = null) or one post. */
export function MoreSheet({ q, post, open, onClose, onEdit, onDeleted, onChanged }: {
  q: QuestionFull; post: Post | null; open: boolean; onClose: () => void;
  onEdit: () => void; onDeleted: () => Promise<void> | void; onChanged: (next: QuestionFull | null) => void;
}) {
  const [reporting, setReporting] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const kind = post ? (post.kind === "answer" ? "answer" : "reply") : "question";
  const can = post ? post.can : q.can;
  const mine = post ? post.mine : q.mine;
  const removed = post ? post.status === "removed" : q.status === "removed";
  const gone = post ? post.status !== "visible" : q.status === "deleted";
  const close = () => { setReporting(false); setNote(null); setErr(null); onClose(); };
  const path = `/questions/${encodeURIComponent(q.id)}${post ? `#p-${post.id}` : ""}`;

  async function run(fn: () => Promise<QuestionFull | null>) {
    setErr(null);
    try {
      onChanged(await fn());
    } catch (e) {
      setErr(e instanceof Error && e.message ? e.message : "That did not work. Try again.");
    }
  }

  return (
    <BottomSheet open={open} onClose={close} title={reporting ? `Report this ${kind}` : `This ${kind}`}
      description={reporting ? "Moderators will look at it. The author is not told who reported." : undefined} width={440}>
      {reporting ? (
        <ReportForm onSend={(r, d) => (post ? questions.reportPost(post.id, r, d) : questions.report(q.id, r, d))}
          onDone={(m) => { setNote(m); setReporting(false); toast({ message: m, tone: "success" }); }} />
      ) : (
        <div className="q-sheet-list">
          {!gone && <Item onClick={() => { close(); void shareLink(path, q.title); }}>Share link</Item>}
          {can.edit && !gone && <Item onClick={() => { close(); onEdit(); }}>Edit</Item>}
          {!post && q.can.close && (
            <Item onClick={() => { void run(() => questions.close(q.id, q.status === "open")); close(); }}>
              {q.status === "open" ? "Close to new answers" : "Reopen to new answers"}
            </Item>
          )}
          {can.delete && post?.status !== "deleted" && (
            <div className="q-sheet-confirm">
              <ConfirmButton label="Delete" className="btn-sm"
                question={post ? "Delete this for good? The text is erased, not archived." : "Delete this question? Its text is erased for good."}
                yesLabel="Delete" onConfirm={async () => {
                  try { await onDeleted(); close(); } catch (e) { setErr(e instanceof Error ? e.message : "Could not delete."); }
                }} />
            </div>
          )}
          {!mine && !gone && <Item danger onClick={() => setReporting(true)}>Report</Item>}
          {note && <p role="status" className="small muted">{note}</p>}
          {err && <p role="alert" className="alert alert-error small">{err}</p>}
          {can.moderate && q.community && (
            <ModTools slug={q.community.slug} kind={post ? "post" : "question"} targetId={post ? post.id : q.id} removed={removed}
              onDone={() => void run(() => questions.get(q.id, q.comment_sort))} />
          )}
        </div>
      )}
    </BottomSheet>
  );
}
