"use client";
import Link from "next/link";
import { YourTurn } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import type { Idea, IdeaMatch, IdeaScores } from "@/lib/api/ideamarket";
import { money, Person, usePersonName } from "@/components/deals/parts";
import { IDEA_STATUS, matchStatus, myTurn } from "./words";

export function IdeaCard({ i, own = false }: { i: Idea; own?: boolean }) {
  const t = i.terms;
  return (
    <article className="card deal-card">
      <div className="spread">
        <h2><Link href={`/idea-market/${encodeURIComponent(i.id)}`}>{i.title}</Link></h2>
        {i.status !== "sealed" && <span className="tag tag-status">{IDEA_STATUS[i.status] ?? i.status}</span>}
      </div>
      <p className="clamp">{i.teaser}</p>
      <div className="row small">
        {i.fields.slice(0, 4).map((f) => <span key={f} className="tag">{f}</span>)}
        {i.scores?.count ? <span><Glyph k="star" size="sm" /> {i.scores.overall?.toFixed(1)} of 5 <span className="muted">({i.scores.count} score{i.scores.count === 1 ? "" : "s"})</span></span> : <span className="muted">Not scored yet</span>}
      </div>
      <div className="row small muted">
        {!own && i.owner_id && <Person id={i.owner_id} />}
        <span>{t?.revenue_share_pct ? `${t.revenue_share_pct}% for ${t.years} years` : "Credit only"}{t?.amount_minor ? ` · ${money(t.amount_minor, t.currency ?? "USD")} once` : ""}</span>
      </div>
    </article>
  );
}

export function MatchCard({ m, showIdea = true }: { m: IdeaMatch; showIdea?: boolean }) {
  const H = showIdea ? "h2" : "h3"; // under the "Builders" heading on an idea's page
  const other = usePersonName(m.role === "owner" ? m.builder_id : m.owner_id);
  return (
    <article className="card deal-card">
      <H><Link href={`/idea-market/matches/${encodeURIComponent(m.id)}`}>{showIdea ? m.idea?.title ?? "Idea" : other}</Link></H>
      <div className="row small">
        {myTurn(m) && <YourTurn />}
        <span className="tag tag-status">{matchStatus(m)}</span>
        {showIdea && <span className="muted">{m.role === "owner" ? "Builder" : "Originator"}: {other}</span>}
      </div>
      {!showIdea && m.pitch && <p className="clamp">{m.pitch}</p>}
    </article>
  );
}

export function ScoreSummary({ scores }: { scores?: IdeaScores | null }) {
  if (!scores?.count) return <p className="muted" style={{ margin: 0 }}>Not scored yet.</p>;
  const f = (n?: number | null) => (n === null || n === undefined ? "–" : n.toFixed(1));
  return (
    <>
      <dl className="deal-stars" aria-label="Scores">
        {(["overall", "novelty", "specificity", "feasibility"] as const).map((k) => <div key={k}><dt>{k === "overall" ? "Overall" : k.charAt(0).toUpperCase() + k.slice(1)}</dt><dd>{f(scores[k])} <span>of 5</span></dd></div>)}
      </dl>
      <p className="small muted" style={{ margin: 0 }}>From {scores.count} member{scores.count === 1 ? "" : "s"} who work{scores.count === 1 ? "s" : ""} in one of the fields. They read the teaser only.</p>
    </>
  );
}
