"use client";
// The "More" sheets of a question page: member actions (share, edit, close, delete, report) first, then the community
// admin tools, clearly apart. Report opens in the same sheet.
import { useState } from "react";
import { questions, type Post, type QuestionFull } from "@/lib/api/questions";
import { ActionItem as Item, ActionNote, ActionSheet, BottomSheet, toast } from "@/components/kit";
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


/** More actions for the question (post = null) or one post: a kit ActionSheet (52px rows, icons, destructive rows
 * last). Delete asks once more in the same sheet; Report opens its form in the same sheet. Community admin tools sit
 * below, set apart. Nothing here shows who wrote an anonymous post. */
export function MoreSheet({ q, post, open, onClose, onEdit, onDeleted, onChanged }: {
  q: QuestionFull; post: Post | null; open: boolean; onClose: () => void;
  onEdit: () => void; onDeleted: () => Promise<void> | void; onChanged: (next: QuestionFull | null) => void;
}) {
  const [mode, setMode] = useState<"menu" | "report" | "delete">("menu");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const kind = post ? (post.kind === "answer" ? "answer" : "reply") : "question";
  const can = post ? post.can : q.can;
  const mine = post ? post.mine : q.mine;
  const removed = post ? post.status === "removed" : q.status === "removed";
  const gone = post ? post.status !== "visible" : q.status === "deleted";
  const close = () => { setMode("menu"); setErr(null); setNote(null); onClose(); };
  const path = `/questions/${encodeURIComponent(q.id)}${post ? `#p-${post.id}` : ""}`;

  async function run(fn: () => Promise<QuestionFull | null>) {
    setErr(null);
    try {
      onChanged(await fn());
    } catch (e) {
      setErr(e instanceof Error && e.message ? e.message : "That did not work. Try again.");
    }
  }
  async function del() {
    setBusy(true);
    setErr(null);
    try { await onDeleted(); close(); } catch (e) { setErr(e instanceof Error ? e.message : "Could not delete."); } finally { setBusy(false); }
  }

  const title = mode === "report" ? `Report this ${kind}` : mode === "delete" ? `Delete this ${kind}?` : `This ${kind}`;
  const description = mode === "report" ? "Moderators will look at it. The author is not told who reported."
    : mode === "delete" ? (post ? "The text is erased for good, not archived." : "Its text is erased for good.") : undefined;

  if (mode === "report") {
    return (
      <BottomSheet open={open} onClose={close} title={title} description={description} width={440}>
        <ReportForm onSend={(r, d) => (post ? questions.reportPost(post.id, r, d) : questions.report(q.id, r, d))}
          onDone={(m) => { toast({ message: m, tone: "success" }); setNote(m); setMode("menu"); }} />
      </BottomSheet>
    );
  }
  if (mode === "delete") {
    return (
      <BottomSheet open={open} onClose={close} title={title} description={description} width={440}
        footer={(
          <div className="q-sheet-foot">
            <button type="button" className="btn btn-ghost" onClick={() => setMode("menu")}>Cancel</button>
            <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void del()}>{busy ? "Deleting…" : "Delete"}</button>
          </div>
        )}>
        {err && <p role="alert" className="alert alert-error small">{err}</p>}
      </BottomSheet>
    );
  }
  return (
    <ActionSheet open={open} onClose={close} title={title} listLabel={`Actions for this ${kind}`}>
      {!gone && <Item glyph="send" onClick={() => { close(); void shareLink(path, q.title); }}>Share link</Item>}
      {can.edit && !gone && <Item glyph="write" onClick={() => { close(); onEdit(); }}>Edit</Item>}
      {!post && q.can.close && (
        <Item glyph={q.status === "open" ? "shut" : "open"} onClick={() => { void run(() => questions.close(q.id, q.status === "open")); close(); }}>
          {q.status === "open" ? "Close to new answers" : "Reopen to new answers"}
        </Item>
      )}
      {note && <ActionNote glyph="done"><span role="status">{note}</span></ActionNote>}
      {!mine && !gone && !note && <Item glyph="report" danger onClick={() => setMode("report")}>Report</Item>}
      {can.delete && post?.status !== "deleted" && <Item glyph="erase" danger onClick={() => setMode("delete")}>Delete</Item>}
      {err && <li><p role="alert" className="alert alert-error small">{err}</p></li>}
      {can.moderate && q.community && (
        <li className="q-sheet-mod"><ModTools slug={q.community.slug} kind={post ? "post" : "question"} targetId={post ? post.id : q.id} removed={removed}
          onDone={() => void run(() => questions.get(q.id, q.comment_sort))} /></li>
      )}
    </ActionSheet>
  );
}
