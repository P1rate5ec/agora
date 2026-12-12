"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { communityLabel, COMMENT_SORTS, questions, type CommentSort, type Post, type QuestionFull } from "@/lib/api/questions";
import { useApi } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { EmptyState, ErrorState, IconButton, Skeleton, SkeletonGroup, SkeletonShape, toast, useTopBarTitle } from "@/components/kit";
import { AuthorLine, Body, CommunityLinks, FieldLinks, StatusBadge, VotePill, errText } from "@/components/questions/parts";
import { findPost, PostNode, type PostAction } from "@/components/questions/Thread";
import { ComposerSheet, restoreDraft } from "@/components/questions/Composer";
import { MoreSheet, shareLink } from "@/components/questions/QuestionSheets";
import { AskForm } from "@/components/questions/AskForm";
import { withPending, type Pending } from "@/components/questions/pending";

/** /questions/{id}: the question, its answers (accepted one pinned) and Reddit-style threaded replies. */
export default function QuestionPage() {
  const { id } = useParams<{ id: string }>();
  const [sort, setSort] = useState<CommentSort>("best");
  const res = useApi(() => questions.get(id, sort), [id, sort]);
  useTopBarTitle(res.data?.community ? communityLabel(res.data.community.slug) : "Question");
  if (res.error) {
    if (res.error === "question not found") {
      return <EmptyState glyph="lack" title="Question not found" text="It does not exist, was deleted, or you can't see it."
        actions={[{ label: "Back to Questions", href: "/questions" }]} />;
    }
    return <ErrorState message={res.error} onRetry={res.reload} />;
  }
  if (res.loading || !res.data) return <QuestionSkeleton />;
  return <Question key={`${res.data.id}:${res.data.comment_sort}`} initial={res.data} sort={sort} onSort={setSort} />;
}

function QuestionSkeleton() {
  return (
    <div className="q-page">
      <SkeletonGroup label="Loading question" className="q-sk-question">
        <SkeletonShape width="30%" />
        <SkeletonShape height={26} width="94%" />
        <SkeletonShape height={26} width="60%" />
        <SkeletonShape width="40%" />
        <SkeletonShape variant="block" height={96} />
      </SkeletonGroup>
      <Skeleton variant="row" count={3} lines={2} label="Loading answers" />
    </div>
  );
}

type Sheet = { kind: "answer" } | { kind: "reply"; post: Post } | { kind: "edit"; post: Post } | { kind: "more"; post: Post | null };
const Share = <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d="M10 3v10M6 7l4-4 4 4M4 12v4h12v-4" /></svg>;
const More = <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="currentColor"><circle cx="4" cy="10" r="1.7" /><circle cx="10" cy="10" r="1.7" /><circle cx="16" cy="10" r="1.7" /></svg>;

function Question({ initial, sort, onSort }: { initial: QuestionFull; sort: CommentSort; onSort: (s: CommentSort) => void }) {
  const router = useRouter();
  const [q, setQ] = useState(initial);
  const [editing, setEditing] = useState(false);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [sheetErr, setSheetErr] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending[]>([]);
  const [focus, setFocus] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [following, setFollowing] = useState(q.following);
  const seq = useRef(0);

  useEffect(() => {
    const target = flash ?? (typeof window !== "undefined" ? window.location.hash.slice(1) : "");
    if (target) document.getElementById(target.startsWith("p-") ? target : `p-${target}`)?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, [flash]);

  const update = (next: QuestionFull | null) => {
    if (next) setQ(next);
    invalidate(["questions"]);
  };

  /** Optimistic insert: the post shows at once (marked "posting…"); the server's thread replaces it, or on failure it is
   * taken out and the sheet reopens with the text and the server's reason. */
  async function post(body: string, anonymous: boolean, parent: Post | null) {
    const tmp: Pending = { id: `tmp-${++seq.current}`, body, anonymous, parentId: parent?.id ?? null, depth: parent ? parent.depth + 1 : 0 };
    const draftKey = parent ? `reply:${parent.id}` : `answer:${q.id}`;
    setSheet(null);
    setSheetErr(null);
    setPending((p) => [...p, tmp]);
    try {
      const next = await questions.post(q.id, parent ? { body, parent_id: parent.id, kind: "reply", anonymous } : { body, kind: "answer", anonymous });
      setPending((p) => p.filter((x) => x.id !== tmp.id));
      update(next);
      if (next.post_id) setFlash(next.post_id);
    } catch (e) {
      setPending((p) => p.filter((x) => x.id !== tmp.id));
      restoreDraft(draftKey, body);
      setSheetErr(errText(e, "That did not post. Try again."));
      setSheet(parent ? { kind: "reply", post: parent } : { kind: "answer" });
    }
  }

  async function follow() {
    const next = !following;
    setFollowing(next);
    try {
      await questions.follow(q.id, next);
      toast(next ? "Following. You'll hear about new answers." : "Unfollowed.");
      invalidate(["questions"]);
    } catch (e) {
      setFollowing(!next);
      toast({ message: errText(e, "That did not work. Try again."), tone: "error" });
    }
  }

  async function accept(p: Post) {
    try {
      update(await questions.accept(q.id, p.accepted ? null : p.id));
      toast({ message: p.accepted ? "Answer unaccepted." : "Marked as the accepted answer.", tone: "success" });
    } catch (e) {
      toast({ message: errText(e, "That did not work. Try again."), tone: "error" });
    }
  }

  const onAction = (kind: PostAction, p: Post) => { setSheetErr(null); setSheet(kind === "reply" ? { kind: "reply", post: p } : { kind: "more", post: p }); };
  const deleted = q.status === "deleted";
  const shown = withPending(q, pending);
  const roots = [...shown.answers, ...shown.replies];
  const focused = focus ? findPost(roots, focus) : null;
  const total = q.answers.length + q.replies.length;

  return (
    <div className="q-page">
      <nav className="q-crumbs small" aria-label="Breadcrumb">
        <Link href="/questions" className="q-back">← Questions</Link>
        {q.community && <><span aria-hidden="true">/</span><CommunityLinks items={[q.community]} /></>}
      </nav>
      <article className="q-question" aria-labelledby="q-title">
        <div className="q-card-top small">
          <FieldLinks fields={q.fields} />
          {q.audience !== "members" && <span className="q-aud">{q.audience === "group" ? `Group: ${q.group?.name ?? ""}` : "Connections only"}</span>}
          <StatusBadge answered={q.answered} status={q.status} />
          {q.status === "closed" && <span className="small muted">Closed to new answers</span>}
        </div>
        {editing ? (
          <AskForm editing={q} onSaved={(next) => { update(next); setEditing(false); toast({ message: "Saved.", tone: "success" }); }} onCancel={() => setEditing(false)} />
        ) : (
          <>
            <h1 className="q-title-lg" id="q-title">{q.title}</h1>
            <AuthorLine author={deleted ? null : q.author} at={q.created_at} edited={q.edited_at} />
            {q.status === "removed" && <p className="alert alert-warning small">Removed{q.removed_reason ? `: ${q.removed_reason}` : " by moderators"}. {q.mine ? "Only you can see it." : "Only you and the other admins see it."}</p>}
            {q.body && <Body text={q.body} className="q-body q-body-lg" />}
            {q.tags.length > 0 && <p className="q-tags small">{q.tags.map((t) => <Link key={t} href={`/questions?tag=${encodeURIComponent(t)}`} className="q-tag">#{t}</Link>)}</p>}
          </>
        )}
        {!deleted && !editing && (
          <div className="q-bar">
            <VotePill score={q.score} myVote={q.my_vote} disabled={!q.can.vote} label="this question" onVote={(v) => questions.vote(q.id, v)} />
            {q.can.follow && (
              <button type="button" className={`q-act q-follow press${following ? " is-on" : ""}`} aria-pressed={following} onClick={follow}>
                {following ? "Following" : "Follow"}
              </button>
            )}
            <span className="q-bar-gap" />
            <IconButton label="Share link" icon={Share} onClick={() => void shareLink(`/questions/${encodeURIComponent(q.id)}`, q.title)} />
            <IconButton label="More actions for this question" icon={More} aria-haspopup="dialog" onClick={() => setSheet({ kind: "more", post: null })} />
          </div>
        )}
      </article>

      {q.can.answer ? (
        <button type="button" className="q-answer-cta press" aria-haspopup="dialog" onClick={() => { setSheetErr(null); setSheet({ kind: "answer" }); }}>
          <span>Write an answer…</span><span className="q-answer-cta-btn" aria-hidden="true">Answer</span>
        </button>
      ) : !deleted && q.status === "open" ? (
        <p className="small muted">You can read this thread, but you can&apos;t answer in it.</p>
      ) : null}

      <section aria-label="Answers" className="q-answers">
        <div className="q-answers-head">
          <h2 className="section-h">{q.answer_count} answer{q.answer_count === 1 ? "" : "s"}</h2>
          {total > 1 && (
            <div className="q-chiprow q-fade" role="group" aria-label="Sort answers" data-scroll-x="">
              {COMMENT_SORTS.map((s) => (
                <button key={s.id} type="button" className={`q-chip q-chip-sm press${sort === s.id ? " is-on" : ""}`} aria-pressed={sort === s.id}
                  onClick={() => onSort(s.id)}>{s.label}</button>
              ))}
            </div>
          )}
        </div>
        {focused ? (
          <>
            <button type="button" className="q-continue q-continue-back press" onClick={() => setFocus(null)}>← Back to the full thread</button>
            <ul className="q-tree q-root">
              <PostNode post={focused} q={q} level={0} flash={flash} onAction={onAction} onAccept={accept} onContinue={(p) => setFocus(p.id)} />
            </ul>
          </>
        ) : roots.length === 0 ? (
          <EmptyState compact glyph="answer" title="No answers yet" text={q.can.answer ? "Be the first to help." : undefined}
            actions={q.can.answer ? [{ label: "Write an answer", onClick: () => setSheet({ kind: "answer" }) }] : []} />
        ) : (
          <ul className="q-tree q-root">
            {roots.map((p) => <PostNode key={p.id} post={p} q={q} level={0} flash={flash} onAction={onAction} onAccept={accept} onContinue={(x) => setFocus(x.id)} />)}
          </ul>
        )}
      </section>

      <ComposerSheet open={sheet?.kind === "answer"} onClose={() => setSheet(null)} title="Your answer" draftKey={`answer:${q.id}`}
        error={sheetErr} placeholder="Write an answer" submitLabel="Post answer" maxLength={10000} allowAnonymous
        onSubmit={(body, anon) => post(body, anon, null)} />
      {sheet?.kind === "reply" && (
        <ComposerSheet open onClose={() => setSheet(null)} title="Reply" draftKey={`reply:${sheet.post.id}`} error={sheetErr}
          description={excerpt(sheet.post.body)}
          placeholder={`Reply to this ${sheet.post.kind === "answer" ? "answer" : "reply"}`} submitLabel="Reply" maxLength={2000} allowAnonymous
          onSubmit={(body, anon) => post(body, anon, sheet.post)} />
      )}
      {sheet?.kind === "edit" && (
        <ComposerSheet open onClose={() => setSheet(null)} title="Edit your post" draftKey={`edit:${sheet.post.id}`} initial={sheet.post.body}
          placeholder="Edit your post" submitLabel="Save" maxLength={sheet.post.kind === "reply" ? 2000 : 10000}
          onSubmit={async (body) => { update(await questions.editPost(sheet.post.id, body)); setSheet(null); toast({ message: "Saved.", tone: "success" }); }} />
      )}
      <MoreSheet q={q} post={sheet?.kind === "more" ? sheet.post : null} open={sheet?.kind === "more"} onClose={() => setSheet(null)}
        onChanged={update}
        onEdit={() => { const p = sheet?.kind === "more" ? sheet.post : null; if (p) setSheet({ kind: "edit", post: p }); else setEditing(true); }}
        onDeleted={async () => {
          const p = sheet?.kind === "more" ? sheet.post : null;
          if (p) {
            await questions.removePost(p.id);
            update(await questions.get(q.id, q.comment_sort));
            toast("Deleted.");
          } else {
            await questions.remove(q.id);
            invalidate(["questions"]);
            toast("Question deleted.");
            router.push("/questions");
          }
        }} />
    </div>
  );
}

const excerpt = (s: string) => (s.length > 140 ? `${s.slice(0, 140)}…` : s);
