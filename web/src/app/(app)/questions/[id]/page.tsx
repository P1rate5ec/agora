"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { COMMENT_SORTS, questions, type CommentSort, type Post, type QuestionFull } from "@/lib/api/questions";
import { useApi } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import {
  Chips, EmptyState, ErrorState, IconButton, SectionHeading, Skeleton, SkeletonGroup, SkeletonShape, toast, useTopBarBack, useTopBarTitle,
} from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { AuthorLine, Body, CommunityLinks, FieldLinks, StatusBadge, VotePill, errText } from "@/components/questions/parts";
import { findPost, PostNode, type PostAction } from "@/components/questions/Thread";
import { ComposerSheet, restoreDraft } from "@/components/questions/Composer";
import { MoreSheet } from "@/components/questions/QuestionSheets";
import { SaveButton } from "@/components/questions/SaveButton";
import { AskForm } from "@/components/questions/AskForm";
import { withPending, type Pending } from "@/components/questions/pending";
import { MoreIcon as More } from "@/components/kit/Buttons";

/** /questions/{id}: the question, its answers (accepted one pinned) and Reddit-style threaded replies. */
export default function QuestionPage() {
  const { id } = useParams<{ id: string }>();
  const [sort, setSort] = useState<CommentSort>("best");
  const res = useApi(() => questions.get(id, sort), [id, sort]);
  // M45: the community's name in sentence case (the bar sets its own case), never "a/slug"; back goes to where you came.
  const c = res.data?.community;
  useTopBarTitle(c?.name || "Question");
  useTopBarBack(c ? { href: `/questions?c=${encodeURIComponent(c.slug)}`, label: c.name || "Community" } : { href: "/questions", label: "Q&A" });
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

type Sheet = { kind: "answer"; anonymous?: boolean } | { kind: "reply"; post: Post; anonymous?: boolean } | { kind: "edit"; post: Post } | { kind: "more"; post: Post | null };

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
      // Reopen with the choice they made: a retry must not go out under a name they had switched off.
      setSheet(parent ? { kind: "reply", post: parent, anonymous } : { kind: "answer", anonymous });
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
      <article className="q-question" aria-labelledby="q-title">
        <div className="q-card-top small">
          {q.community && <CommunityLinks items={[q.community]} />}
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
              <button type="button" className={`q-act q-follow press${following ? " is-on" : ""}`} aria-pressed={following} onClick={follow}
                title={following ? "Following: you hear about new answers" : "Follow: hear about new answers"}>
                <Glyph k="ear" size="sm" /><span className="q-follow-text">{following ? "Following" : "Follow"}</span>
              </button>
            )}
            <span className="q-bar-gap" />
            {(q.can.save ?? q.saved !== undefined) && <SaveButton id={q.id} saved={!!q.saved} title={q.title} />}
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
        <SectionHeading glyph="answer">{q.answer_count === 0 ? "Answers" : `${q.answer_count} answer${q.answer_count === 1 ? "" : "s"}`}</SectionHeading>
        {total > 1 && (
          <Chips className="q-answer-sort" label="Sort answers" value={sort} onChange={(id) => onSort(id as CommentSort)}
            items={COMMENT_SORTS.map((s) => ({ id: s.id, label: s.label }))} />
        )}
        {focused ? (
          <>
            <button type="button" className="q-continue q-continue-back press" onClick={() => setFocus(null)}><span aria-hidden="true">‹ </span>Back to the full thread</button>
            <ul className="q-tree q-root">
              <PostNode post={focused} q={q} level={0} flash={flash} onAction={onAction} onAccept={accept} onContinue={(p) => setFocus(p.id)} />
            </ul>
          </>
        ) : roots.length === 0 ? (
          // One way to answer (design review): the "Write an answer…" bar above already opens the sheet.
          <EmptyState compact glyph="answer" title="No answers yet" text={q.can.answer ? "Be the first to help." : undefined} />
        ) : (
          <ul className="q-tree q-root">
            {roots.map((p) => <PostNode key={p.id} post={p} q={q} level={0} flash={flash} onAction={onAction} onAccept={accept} onContinue={(x) => setFocus(x.id)} />)}
          </ul>
        )}
      </section>

      <ComposerSheet open={sheet?.kind === "answer"} onClose={() => setSheet(null)} title="Your answer" draftKey={`answer:${q.id}`}
        error={sheetErr} placeholder="Write an answer" submitLabel="Post answer" maxLength={10000} allowAnonymous
        standing={q.reply_anonymous} anonymous={(sheet?.kind === "answer" ? sheet.anonymous : undefined) ?? !!q.reply_anonymous}
        onSubmit={(body, anon) => post(body, anon, null)} />
      {sheet?.kind === "reply" && (
        <ComposerSheet open onClose={() => setSheet(null)} title="Reply" draftKey={`reply:${sheet.post.id}`} error={sheetErr}
          description={excerpt(sheet.post.body)}
          placeholder={`Reply to this ${sheet.post.kind === "answer" ? "answer" : "reply"}`} submitLabel="Reply" maxLength={2000} allowAnonymous
          standing={q.reply_anonymous} anonymous={sheet.anonymous ?? !!q.reply_anonymous}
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
