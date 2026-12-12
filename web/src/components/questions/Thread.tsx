"use client";
// A Reddit-style comment tree. Each post has a thin rail on its left: tap it to collapse the whole branch. Indentation
// stops growing after a few levels (so depth 8 stays readable on a 320px phone), and from CONTINUE_AT on a branch
// opens on its own ("Continue this thread"). Actions: vote pill, Reply, Accept (for the asker), and a More sheet.
import { useState } from "react";
import { questions, type Post, type QuestionFull } from "@/lib/api/questions";
import { IconButton } from "@/components/kit";
import { AuthorLine, Body, VotePill } from "./parts";

/** Levels below the thread root at which a branch is opened on its own instead of indenting further. */
export const CONTINUE_AT = 6;

export type PostAction = "reply" | "more";

export function countAll(p: Post): number {
  return p.replies.reduce((n, r) => n + 1 + countAll(r), 0);
}

export function findPost(list: Post[], id: string): Post | null {
  for (const p of list) {
    if (p.id === id) return p;
    const hit = findPost(p.replies, id);
    if (hit) return hit;
  }
  return null;
}

const More = <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="currentColor"><circle cx="4" cy="10" r="1.7" /><circle cx="10" cy="10" r="1.7" /><circle cx="16" cy="10" r="1.7" /></svg>;

export function PostNode({ post, q, level, flash, onAction, onAccept, onContinue }: {
  post: Post; q: QuestionFull; level: number; flash?: string | null;
  onAction: (kind: PostAction, post: Post) => void; onAccept: (post: Post) => void; onContinue: (post: Post) => void;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const gone = post.status !== "visible";
  const pending = post.id.startsWith("tmp-");
  const hidden = countAll(post);
  const label = post.kind === "answer" ? "answer" : "reply";
  const cls = ["q-post", post.accepted && "q-accepted", collapsed && "q-collapsed", pending && "is-pending", flash === post.id && "is-new",
    level >= 2 && "lv-2", level >= 4 && "lv-4"].filter(Boolean).join(" ");

  return (
    <li id={`p-${post.id}`} className={cls} aria-busy={pending || undefined}>
      <button type="button" className="q-line" aria-label={`${collapsed ? "Expand" : "Collapse"} this ${label} and its replies`}
        aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)} />
      <div className="q-post-main">
        <div className="q-post-self">
        <div className="q-post-head">
          <AuthorLine author={gone && !post.mine ? null : post.author} at={post.created_at} edited={post.edited_at}>
            {post.accepted && <span className="q-badge is-solved">Accepted answer</span>}
            {collapsed && <span className="small muted">· {post.score} point{Math.abs(post.score) === 1 ? "" : "s"}</span>}
            {collapsed && hidden > 0 && <span className="small muted">· {hidden} repl{hidden === 1 ? "y" : "ies"} hidden</span>}
            {pending && <span className="small muted">· posting…</span>}
          </AuthorLine>
        </div>
        {collapsed ? null : post.status === "deleted" ? <p className="muted small q-gone">[deleted]</p>
              : post.status === "removed" ? (
                <div className="stack" style={{ gap: 4 }}>
                  <p className="alert alert-warning small">{post.mine
                    ? <>Removed{post.removed_reason ? `: ${post.removed_reason}` : " by moderators"}. Only you can see it.</>
                    : <>Removed{post.removed_reason ? `: ${post.removed_reason}` : ""}. Only you and the other admins see it.</>}</p>
                  <Body text={post.body} />
                </div>
              ) : <Body text={post.body} />}
            {!collapsed && !pending && (
              <div className="q-post-acts">
                {!gone && (
                  <VotePill score={post.score} myVote={post.my_vote} disabled={!post.can.vote} label={`this ${label}`}
                    onVote={(v) => questions.votePost(post.id, v)} />
                )}
                {!gone && post.can.reply && (
                  <button type="button" className="q-act press" onClick={() => onAction("reply", post)}>Reply</button>
                )}
                {!gone && post.can.accept && (
                  <button type="button" className={`q-act press${post.accepted ? " is-accepted" : ""}`} aria-pressed={post.accepted}
                    onClick={() => onAccept(post)}>{post.accepted ? "Unaccept" : "Accept answer"}</button>
                )}
                {(!gone || post.can.moderate || post.can.delete) && (
                  <IconButton label={`More actions for this ${label}`} icon={More} className="q-more-btn" aria-haspopup="dialog"
                    onClick={() => onAction("more", post)} />
                )}
              </div>
            )}
        </div>
        {!collapsed && (
          <>
            {post.replies.length > 0 && (level + 1 >= CONTINUE_AT ? (
              <button type="button" className="q-continue press" onClick={() => onContinue(post)}>
                Continue this thread <span aria-hidden="true">→</span>
                <span className="small muted"> {hidden} more repl{hidden === 1 ? "y" : "ies"}</span>
              </button>
            ) : (
              <ul className="q-tree" aria-label={`Replies to this ${label}`}>
                {post.replies.map((r) => (
                  <PostNode key={r.id} post={r} q={q} level={level + 1} flash={flash} onAction={onAction} onAccept={onAccept} onContinue={onContinue} />
                ))}
              </ul>
            ))}
          </>
        )}
      </div>
    </li>
  );
}
