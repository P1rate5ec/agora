"use client";
import Link from "next/link";
import { MIN_QUERY, PEOPLE_RESTING, SEARCH_TYPES, type ResultType, type SearchResponse, type SearchResult, type SearchType } from "@/lib/api/search";
import type { GlyphName } from "@/lib/glyphs";
import { Avatar, EmptyState, Tabs } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { MembershipBadge } from "@/components/groups/MembershipState";
import { Highlight } from "./Highlight";

export const TYPE_LABELS: Record<SearchType, string> = {
  all: "All", people: "People", groups: "Groups", posts: "Posts", questions: "Questions", papers: "Papers", messages: "Your chats",
};
const ORDER: ResultType[] = ["people", "groups", "posts", "questions", "papers", "messages"];
const PER_TYPE_IN_ALL = 5;
const ICON: Record<ResultType, GlyphName> = {
  people: "person", groups: "group", posts: "publish", questions: "question", papers: "read", messages: "talk",
};
/** Tab and panel ids: "search-tab-<type>" / "search-panel-<type>". */
export const SEARCH_TABS_BASE = "search";

/** One tab per type (kit Tabs: arrows, Home and End move and select; scrolls sideways on phones). */
export function SearchTabs({ active, onChange }: { active: SearchType; onChange: (t: SearchType) => void }) {
  return (
    <Tabs base={SEARCH_TABS_BASE} label="What to search" value={active} onChange={(t) => onChange(t as SearchType)}
      items={SEARCH_TYPES.map((t) => ({ id: t, label: TYPE_LABELS[t] }))} />
  );
}

function ResultLink({ r, query }: { r: SearchResult; query: string }) {
  const title = <Highlight text={r.title} query={query} />;
  if (!r.url) return <span>{title}</span>;
  if (/^https?:\/\//.test(r.url)) {
    return (
      <a href={r.url} target="_blank" rel="noopener noreferrer">
        {title}<span className="sr-only"> (opens in a new tab)</span>
      </a>
    );
  }
  return <Link href={r.url}>{title}</Link>;
}

function ResultItem({ r, query }: { r: SearchResult; query: string }) {
  return (
    <li className="sr-row">
      {r.type === "people"
        ? <Avatar name={r.title} userId={r.id} size="md" />
        : r.type === "groups" ? <Avatar name={r.title} size="md" kind="group" />
        : <span className="sr-icon" aria-hidden="true"><Glyph k={ICON[r.type]} /></span>}
      <div className="sr-body">
        <div className="sr-title">
          <ResultLink r={r} query={query} />
          {r.type === "groups" && r.member === false && (!r.state || r.state === "none") && <span className="tag">Public group: ask to join</span>}
          {r.type === "groups" && r.state && r.state !== "none" && <MembershipBadge state={r.state} />}
          {r.type === "papers" && r.mine && <span className="tag">Yours</span>}
        </div>
        {r.snippet && <p className="sr-snippet"><Highlight text={r.snippet} query={query} /></p>}
      </div>
    </li>
  );
}

function ResultList({ items, label, query }: { items: SearchResult[]; label: string; query: string }) {
  return (
    <ul className="sr-list" aria-label={label}>
      {items.map((r) => <ResultItem key={`${r.type}:${r.id}`} r={r} query={query} />)}
    </ul>
  );
}

/** The results for one response. "All" groups results by type, with a link to each type's own tab. */
export function SearchResultsView({ data, onShowType, onRetry }: {
  data: SearchResponse; onShowType: (t: SearchType) => void; onRetry?: () => void;
}) {
  // People search has its own rate limit: when it is used up, a quiet row instead of an error (pen test #3).
  const resting = data.unavailable?.people !== undefined;
  const unavailable = (Object.entries(data.unavailable ?? {}) as [ResultType, string][]).filter(([t]) => t !== "people");
  const notes = (resting || unavailable.length > 0) && (
    <>
      {resting && (
        <p className="sr-resting" role="status">
          <Glyph k="person" size="sm" /><span>{PEOPLE_RESTING}</span>
          {onRetry && <button type="button" className="dc-quiet" onClick={onRetry}>Try again</button>}
        </p>
      )}
      {unavailable.length > 0 && (
        <ul className="small muted" aria-label="Not searched" style={{ paddingLeft: 18 }}>
          {unavailable.map(([t, why]) => <li key={t}>{TYPE_LABELS[t]}: {why}</li>)}
        </ul>
      )}
    </>
  );
  if (data.query.length < MIN_QUERY) {
    return <EmptyState glyph="search" compact text={`Type at least ${MIN_QUERY} characters to search.`} />;
  }
  if (data.results.length === 0 && resting && data.type === "people") return <>{notes}</>;
  if (data.results.length === 0) {
    return (
      <>
        <EmptyState glyph="search" title="No matches"
          text={`No matches for “${data.query}”. Try other words${data.type !== "all" ? " or another tab" : ", a method or a field"}.`}
          actions={data.type !== "all"
            ? [{ label: "Search everything", onClick: () => onShowType("all") }, { label: "Discover people", href: "/discover" }]
            : [{ label: "Discover people", href: "/discover" }, { label: "Browse groups", href: "/groups/explore" }]} />
        {notes}
      </>
    );
  }
  const count = <p className="sr-only" aria-live="polite">{data.results.length} results</p>;
  if (data.type !== "all") {
    return <>{count}<ResultList items={data.results} label={TYPE_LABELS[data.type]} query={data.query} />{notes}</>;
  }
  return (
    <div>
      {count}
      {ORDER.map((t) => {
        const items = data.results.filter((r) => r.type === t);
        if (!items.length) return null;
        return (
          <section key={t} className="sr-section" aria-labelledby={`search-sec-${t}`}>
            <h2 id={`search-sec-${t}`} className="dc-section-h">{TYPE_LABELS[t]}</h2>
            <ResultList items={items} label={TYPE_LABELS[t]} query={data.query} />
            {items.length >= PER_TYPE_IN_ALL && (
              <button type="button" className="dc-quiet" style={{ alignSelf: "flex-start" }} onClick={() => onShowType(t)}>
                See all {TYPE_LABELS[t].toLowerCase()}
              </button>
            )}
          </section>
        );
      })}
      {notes}
    </div>
  );
}
