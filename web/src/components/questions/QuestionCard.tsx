"use client";
import Link from "next/link";
import { questions, type QuestionBrief } from "@/lib/api/questions";
import { SkeletonGroup, SkeletonShape } from "@/components/kit";
import { AuthorLine, CommunityLinks, FieldLinks, StatusBadge, VotePill } from "./parts";
import { SaveButton } from "./SaveButton";

/** One row of the list: vote column, community, title (the hero), excerpt, author, age, answer count, status. The
 * whole card is tappable through the title link's stretched hit area; inner links and the vote pill sit above it. */
export function QuestionCard({ q }: { q: QuestionBrief }) {
  const href = `/questions/${encodeURIComponent(q.id)}`;
  const n = q.answer_count;
  return (
    <article className={`q-card${q.answered ? " is-solved" : ""}`} aria-labelledby={`qt-${q.id}`}>
      <div className="q-card-side">
        <VotePill vertical score={q.score} myVote={q.my_vote} disabled={q.mine || (q.status !== "open" && q.status !== "closed")}
          label={`the question ${q.title}`} onVote={(v) => questions.vote(q.id, v)} />
      </div>
      <div className="q-card-main">
        <div className="q-card-top small">
          <CommunityLinks items={q.communities} />
          <FieldLinks fields={q.fields} />
          {q.audience !== "members" && (
            <span className="q-aud" title={q.audience === "group" ? "Only members of this group see it" : "Only the asker's connections see it"}>
              {q.audience === "group" ? (q.group?.name ?? "Group") : "Connections"}
            </span>
          )}
        </div>
        <h2 className="q-title" id={`qt-${q.id}`}><Link href={href} className="q-stretch">{q.title}</Link></h2>
        {q.excerpt && <p className="q-excerpt">{q.excerpt}</p>}
        {q.tags.length > 0 && (
          <div className="q-tags small">
            {q.tags.map((t) => <Link key={t} href={`/questions?tag=${encodeURIComponent(t)}`} className="q-tag">#{t}</Link>)}
          </div>
        )}
        <div className="q-card-foot">
          {/* Status and answers follow the author and wrap under it; the bookmark alone keeps the right edge on every card. */}
          <div className="q-card-by">
            <AuthorLine author={q.author} at={q.created_at} edited={q.edited_at} />
            <span className="q-card-stats small">
              <StatusBadge answered={q.answered} status={q.status} />
              <span className={`q-count${n === 0 ? " is-zero" : ""}`}>{n === 0 ? "No answers yet" : `${n} answer${n === 1 ? "" : "s"}`}</span>
            </span>
          </div>
            {/* Save sits in the meta row, not stranded under the vote pill (D3). */}
            {q.saved !== undefined && <SaveButton key={String(q.saved)} id={q.id} saved={q.saved} title={q.title} />}
        </div>
      </div>
    </article>
  );
}

/** Placeholder cards while the list loads (same rhythm as the real ones, so nothing jumps). */
export function QuestionCardSkeleton({ count = 4 }: { count?: number }) {
  return (
    <SkeletonGroup label="Loading questions" className="q-list">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="q-card q-card-sk">
          <SkeletonShape variant="block" width={44} height={96} className="q-sk-vote" />
          <div className="q-card-main q-sk-lines">
            <SkeletonShape width="34%" />
            <SkeletonShape height={18} width={i % 2 ? "88%" : "96%"} />
            <SkeletonShape height={18} width={i % 2 ? "52%" : "64%"} />
            <SkeletonShape width="46%" />
          </div>
        </div>
      ))}
    </SkeletonGroup>
  );
}
