"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Link from "next/link";
import { COMMENT_SORTS, questions, type CommentSort, type QuestionFull } from "@/lib/api/questions";
import { useApi } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { ConfirmButton } from "@/components/Confirm";
import { AuthorLine, Body, CommunityLinks, FieldLinks, ReportForm, VoteArrows, errText } from "@/components/questions/parts";
import { Composer, PostNode } from "@/components/questions/Thread";
import { AskForm } from "@/components/questions/AskForm";
import { ModTools } from "@/components/questions/ModTools";

/** /questions/{id}: the question, its answers (accepted one pinned) and Reddit-style threaded replies. */
export default function QuestionPage() {
  const { id } = useParams<{ id: string }>();
  const [sort, setSort] = useState<CommentSort>("best");
  const res = useApi(() => questions.get(id, sort), [id, sort]);
  if (res.error) {
    return (
      <div className="stack">
        <p role="alert" className="alert alert-error">{res.error === "question not found" ? "This question does not exist, or you can't see it." : res.error}</p>
        <Link href="/questions" className="btn btn-sm" style={{ alignSelf: "flex-start" }}>Back to Questions</Link>
      </div>
    );
  }
  if (res.loading || !res.data) return <p className="muted" aria-live="polite">Loading…</p>;
  return <Question key={`${res.data.id}:${res.data.comment_sort}`} initial={res.data} sort={sort} onSort={setSort} />;
}

function Question({ initial, sort, onSort }: { initial: QuestionFull; sort: CommentSort; onSort: (s: CommentSort) => void }) {
  const router = useRouter();
  const [q, setQ] = useState(initial);
  const [mode, setMode] = useState<"none" | "edit" | "report">("none");
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    const target = q.post_id ?? (typeof window !== "undefined" ? window.location.hash.slice(1) : "");
    if (target) document.getElementById(target.startsWith("p-") ? target : `p-${target}`)?.scrollIntoView?.({ block: "center" });
  }, [q.post_id]);

  const update = (next: QuestionFull | null) => {
    if (next) setQ(next);
    invalidate(["questions"]);
  };
  async function run(fn: () => Promise<QuestionFull | null>) {
    setErr(null);
    try {
      update(await fn());
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    }
  }
  const deleted = q.status === "deleted";
  const total = q.answers.length + q.replies.length;

  return (
    <div className="stack q-page">
      <Link href="/questions" className="small">← Questions</Link>
      <article className="q-question" aria-labelledby="q-title">
        <VoteArrows score={q.score} myVote={q.my_vote} disabled={!q.can.vote} label="this question" onVote={(v) => questions.vote(q.id, v)} />
        <div className="q-card-main stack">
          <div className="q-card-top small">
            <CommunityLinks items={q.communities} />
            <FieldLinks fields={q.fields} />
            {q.audience !== "members" && <span className="tag">{q.audience === "group" ? `Group: ${q.group?.name ?? ""}` : "Connections only"}</span>}
            {q.answered && <span className="tag tag-accent">Solved</span>}
            {q.status === "closed" && <span className="tag">Closed to new answers</span>}
          </div>
          {mode === "edit" ? (
            <AskForm editing={q} onSaved={(next) => { update(next); setMode("none"); }} onCancel={() => setMode("none")} />
          ) : (
            <>
              <h1 className="q-title-lg" id="q-title">{q.title}</h1>
              <AuthorLine author={deleted ? null : q.author} at={q.created_at} edited={q.edited_at} />
              {q.status === "removed" && <p className="alert alert-warning small">Removed{q.removed_reason ? `: ${q.removed_reason}` : " by moderators"}. {q.mine ? "Only you can see it." : "Only you and the other admins see it."}</p>}
              {q.body && <Body text={q.body} />}
              {q.tags.length > 0 && <p className="row small">{q.tags.map((t) => <Link key={t} href={`/questions?tag=${encodeURIComponent(t)}`} className="tag">#{t}</Link>)}</p>}
            </>
          )}
          {!deleted && mode !== "edit" && (
            <div className="q-actions row">
              {q.can.follow && (
                <button type="button" className="btn btn-sm" aria-pressed={q.following}
                  onClick={() => run(async () => { const r = await questions.follow(q.id, !q.following); return { ...q, following: r.following }; })}>
                  {q.following ? "Following" : "Follow"}
                </button>
              )}
              {q.can.edit && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode("edit")}>Edit</button>}
              {q.can.close && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => run(() => questions.close(q.id, q.status === "open"))}>
                  {q.status === "open" ? "Close to new answers" : "Reopen"}
                </button>
              )}
              {q.can.delete && (
                <ConfirmButton label="Delete" question="Delete this question? Its text is erased for good." yesLabel="Delete" className="btn-sm btn-ghost"
                  onConfirm={async () => { try { await questions.remove(q.id); invalidate(["questions"]); router.push("/questions"); } catch (e) { setErr(errText(e, "Could not delete.")); } }} />
              )}
              {!q.mine && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(mode === "report" ? "none" : "report")}>Report</button>}
            </div>
          )}
          {q.can.moderate && q.community && (
            <div className="q-actions row">
              <ModTools slug={q.community.slug} kind="question" targetId={q.id} removed={q.status === "removed"}
                onDone={() => run(() => questions.get(q.id, sort))} />
            </div>
          )}
          {mode === "report" && <ReportForm onSend={(r, d) => questions.report(q.id, r, d)} onDone={(m) => { setNote(m); setMode("none"); }} />}
          {note && <p role="status" className="small muted">{note}</p>}
          {err && <p role="alert" className="alert alert-error small">{err}</p>}
        </div>
      </article>

      {q.can.answer ? (
        <section aria-label="Your answer">
          <Composer placeholder="Write an answer" submitLabel="Post answer" maxLength={10000} allowAnonymous
            onSubmit={async (body, anonymous) => update(await questions.post(q.id, { body, kind: "answer", anonymous }))} />
        </section>
      ) : !deleted && q.status === "open" ? (
        <p className="small muted">You can read this thread, but you can&apos;t answer in it.</p>
      ) : null}

      <section aria-label="Answers" className="stack">
        <div className="spread">
          <h2 className="section-h">{q.answer_count} answer{q.answer_count === 1 ? "" : "s"}</h2>
          {total > 1 && (
            <label className="small row">Sort by
              <select value={sort} onChange={(e) => onSort(e.target.value as CommentSort)} aria-label="Sort answers">
                {COMMENT_SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </select>
            </label>
          )}
        </div>
        {total === 0 ? <p className="muted small">No answers yet.{q.can.answer ? " Be the first." : ""}</p> : (
          <ul className="q-tree q-root">
            {[...q.answers, ...q.replies].map((p) => <PostNode key={p.id} post={p} q={q} onChange={update} />)}
          </ul>
        )}
      </section>
    </div>
  );
}
