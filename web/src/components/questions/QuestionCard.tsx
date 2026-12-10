"use client";
import Link from "next/link";
import { questions, type QuestionBrief } from "@/lib/api/questions";
import { AuthorLine, CommunityLinks, FieldLinks, VoteArrows } from "./parts";

/** One row of the list: vote column, title, communities and tags, author and age, answer count. */
export function QuestionCard({ q }: { q: QuestionBrief }) {
  const href = `/questions/${encodeURIComponent(q.id)}`;
  return (
    <article className="q-card" aria-labelledby={`qt-${q.id}`}>
      <VoteArrows score={q.score} myVote={q.my_vote} disabled={q.mine || q.status !== "open" && q.status !== "closed"}
        label={`the question ${q.title}`} onVote={(v) => questions.vote(q.id, v)} />
      <div className="q-card-main">
        <div className="q-card-top small">
          <CommunityLinks items={q.communities} />
          <FieldLinks fields={q.fields} />
          {q.audience !== "members" && (
            <span className="tag" title={q.audience === "group" ? "Only members of this group see it" : "Only the asker's connections see it"}>
              {q.audience === "group" ? (q.group?.name ?? "Group") : "Connections"}
            </span>
          )}
          {q.answered && <span className="tag tag-accent">Solved</span>}
          {q.status === "closed" && <span className="tag">Closed</span>}
          {q.status === "removed" && <span className="tag">Removed</span>}
        </div>
        <h2 className="q-title" id={`qt-${q.id}`}><Link href={href}>{q.title}</Link></h2>
        {q.excerpt && <p className="q-excerpt small muted">{q.excerpt}</p>}
        <div className="q-card-foot">
          <AuthorLine author={q.author} at={q.created_at} edited={q.edited_at} />
          <Link href={href} className="small q-count">{q.answer_count} answer{q.answer_count === 1 ? "" : "s"}</Link>
          {q.tags.map((t) => <Link key={t} href={`/questions?tag=${encodeURIComponent(t)}`} className="tag">#{t}</Link>)}
        </div>
      </div>
    </article>
  );
}
