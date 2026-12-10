"use client";
// A Reddit-style comment tree: each post has a thread line you can click to collapse its whole subtree, vote arrows,
// and Reply / Edit / Delete / Report / Accept actions as the server's `can` flags allow.
import { useState, type FormEvent } from "react";
import { questions, type Post, type QuestionFull } from "@/lib/api/questions";
import { ConfirmButton } from "@/components/Confirm";
import { AuthorLine, Body, ReportForm, VoteArrows, errText } from "./parts";
import { ModTools } from "./ModTools";

/** On phones, replies from this depth on stop indenting further so deep threads stay readable at 320px. */
const FLAT_FROM = 4;

export function Composer({ placeholder, submitLabel, maxLength, allowAnonymous, initial = "", onSubmit, onCancel, autoFocus }: {
  placeholder: string; submitLabel: string; maxLength: number; allowAnonymous?: boolean; initial?: string;
  onSubmit: (body: string, anonymous: boolean) => Promise<void>; onCancel?: () => void; autoFocus?: boolean;
}) {
  const [body, setBody] = useState(initial);
  const [anon, setAnon] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await onSubmit(body.trim(), anon);
      setBody("");
    } catch (ex) {
      setErr(errText(ex, "That did not post. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="q-composer stack" onSubmit={submit}>
      <textarea aria-label={placeholder} placeholder={placeholder} maxLength={maxLength} value={body} autoFocus={autoFocus}
        rows={body.split("\n").length > 3 ? 6 : 3} onChange={(e) => setBody(e.target.value)} />
      <div className="spread">
        {allowAnonymous ? (
          <label className="check small"><input type="checkbox" checked={anon} onChange={(e) => setAnon(e.target.checked)} /> Post anonymously</label>
        ) : <span />}
        <span className="row">
          <span className="small muted" aria-hidden="true">{body.length}/{maxLength}</span>
          {onCancel && <button type="button" className="btn btn-sm btn-ghost" onClick={onCancel}>Cancel</button>}
          <button type="submit" className="btn btn-sm btn-primary" disabled={busy || !body.trim()}>{submitLabel}</button>
        </span>
      </div>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </form>
  );
}

function countAll(p: Post): number {
  return p.replies.reduce((n, r) => n + 1 + countAll(r), 0);
}

export function PostNode({ post, q, onChange }: { post: Post; q: QuestionFull; onChange: (next: QuestionFull | null) => void }) {
  const [collapsed, setCollapsed] = useState(false);
  const [mode, setMode] = useState<"none" | "reply" | "edit" | "report">("none");
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const gone = post.status !== "visible";
  const hidden = countAll(post);
  const label = post.kind === "answer" ? "answer" : "reply";

  async function run(fn: () => Promise<QuestionFull | null | void>) {
    setErr(null);
    try {
      const next = await fn();
      onChange(next ?? null);
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    }
  }

  return (
    <li id={`p-${post.id}`} className={`q-post${post.accepted ? " q-accepted" : ""}${collapsed ? " q-collapsed" : ""}`}
      data-flat={post.depth >= FLAT_FROM ? "" : undefined}>
      <button type="button" className="q-line" aria-label={`${collapsed ? "Expand" : "Collapse"} this ${label} and its replies`}
        aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)} />
      <div className="q-post-main">
        <div className="q-post-head">
          <button type="button" className="q-toggle small" aria-hidden="true" tabIndex={-1} onClick={() => setCollapsed(!collapsed)}>
            {collapsed ? "[+]" : "[–]"}
          </button>
          <AuthorLine author={gone && !post.mine ? null : post.author} at={post.created_at} edited={post.edited_at}>
            {post.accepted && <span className="tag tag-accent">Accepted answer</span>}
            {!gone && <span className="small muted">· {post.score} point{Math.abs(post.score) === 1 ? "" : "s"}</span>}
            {collapsed && hidden > 0 && <span className="small muted">· {hidden} repl{hidden === 1 ? "y" : "ies"} hidden</span>}
          </AuthorLine>
        </div>
        {!collapsed && (
          <>
            {post.status === "deleted" ? <p className="muted small">[deleted]</p>
              : post.status === "removed" ? (
                <div className="stack" style={{ gap: 4 }}>
                  <p className="alert alert-warning small">{post.mine
                    ? <>Removed{post.removed_reason ? `: ${post.removed_reason}` : " by moderators"}. Only you can see it.</>
                    : <>Removed{post.removed_reason ? `: ${post.removed_reason}` : ""}. Only you and the other admins see it.</>}</p>
                  <Body text={post.body} />
                </div>
              ) : mode === "edit" ? (
                <Composer placeholder="Edit your post" submitLabel="Save" maxLength={post.kind === "reply" ? 2000 : 10000} initial={post.body} autoFocus
                  onCancel={() => setMode("none")} onSubmit={async (body) => { onChange(await questions.editPost(post.id, body)); setMode("none"); }} />
              ) : <Body text={post.body} />}
            {!gone && (
              <div className="q-actions row">
                <VoteArrows horizontal score={post.score} myVote={post.my_vote} disabled={!post.can.vote} label={`this ${label}`}
                  onVote={(v) => questions.votePost(post.id, v)} />
                {post.can.reply && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(mode === "reply" ? "none" : "reply")}>Reply</button>}
                {post.can.accept && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => run(() => questions.accept(q.id, post.accepted ? null : post.id))}>
                    {post.accepted ? "Unaccept" : "Accept answer"}
                  </button>
                )}
                {post.can.edit && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(mode === "edit" ? "none" : "edit")}>Edit</button>}
                {post.can.delete && (
                  <ConfirmButton label="Delete" question="Delete this for good? The text is erased, not archived." yesLabel="Delete"
                    className="btn-sm btn-ghost" onConfirm={() => run(async () => { await questions.removePost(post.id); return questions.get(q.id, q.comment_sort); })} />
                )}
                {!post.mine && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(mode === "report" ? "none" : "report")}>Report</button>}
              </div>
            )}
            {post.can.moderate && q.community && (
              <div className="q-actions row">
                <ModTools slug={q.community.slug} kind="post" targetId={post.id} removed={post.status === "removed"}
                  onDone={() => run(() => questions.get(q.id, q.comment_sort))} />
              </div>
            )}
            {mode === "reply" && (
              <Composer placeholder={`Reply to this ${label}`} submitLabel="Reply" maxLength={2000} allowAnonymous autoFocus
                onCancel={() => setMode("none")}
                onSubmit={async (body, anonymous) => { onChange(await questions.post(q.id, { body, parent_id: post.id, kind: "reply", anonymous })); setMode("none"); }} />
            )}
            {mode === "report" && (
              <ReportForm onSend={(r, d) => questions.reportPost(post.id, r, d)} onDone={(m) => { setNote(m); setMode("none"); }} />
            )}
            {note && <p role="status" className="small muted">{note}</p>}
            {err && <p role="alert" className="alert alert-error small">{err}</p>}
            {post.replies.length > 0 && (
              <ul className="q-tree" aria-label={`Replies to this ${label}`}>
                {post.replies.map((r) => <PostNode key={r.id} post={r} q={q} onChange={onChange} />)}
              </ul>
            )}
          </>
        )}
      </div>
    </li>
  );
}
