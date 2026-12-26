"use client";
import { keep, restored } from "@/lib/feed/restore";
import Link from "next/link";
import { Suspense, useState, useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  questions, QUESTION_SCOPES, QUESTION_SORTS, TOP_WINDOWS,
  type QuestionBrief, type QuestionScope, type QuestionSort, type TopWindow,
} from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { EmptyState, ErrorState, Fab, IconButton, PullToRefresh, Tabs, TabPanel, useInfiniteScroll, useTopBarAction, type StateAction } from "@/components/kit";
import { QuestionCard, QuestionCardSkeleton } from "@/components/questions/QuestionCard";
import { CommunityHeader, CommunityRail } from "@/components/questions/Community";
import { CommunityChips, SearchToggle, SortControl } from "@/components/questions/ListControls";
import { errText } from "@/components/questions/parts";

/** /questions?scope=&sort=&t=&c=&tag=&q= : Agora's open-questions forum, Reddit style. */
/** The top bar's own search icon (MobileNav), so the Q&A search looks like search everywhere else. */
const SEARCH_ICON = (
  <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" focusable="false">
    <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
    <path d="M12.5 12.5 L17 17" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
  </svg>
);

export default function QuestionsPage() {
  return (
    <Suspense fallback={<QuestionCardSkeleton />}>
      <Forum />
    </Suspense>
  );
}

type Scope = Exclude<QuestionScope, "group">;
const pick = <T extends string>(v: string | null, all: readonly { id: T }[], d: T): T =>
  (all.find((x) => x.id === v)?.id ?? d);

function Forum() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname() ?? "/questions";
  const scope = pick<Scope>(params.get("scope"), QUESTION_SCOPES, "all");
  const sort = pick<QuestionSort>(params.get("sort"), QUESTION_SORTS, "hot");
  const t = pick<TopWindow>(params.get("t"), TOP_WINDOWS, sort === "top" ? "week" : "all");
  const community = params.get("c") ?? "";
  const tag = params.get("tag") ?? "";
  const field = params.get("field") ?? "";
  const q = params.get("q") ?? "";
  const go = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    router.replace(`${path}?${next.toString()}`);
  };
  const timed = sort === "top" || sort === "controversial";
  const filters = { scope, sort, t: timed ? t : undefined, c: community || undefined, field: field || undefined, tag: tag || undefined, q: q || undefined };

  // Back from a question shows the further pages that were loaded, not only the first one.
  const [extra, setExtra] = useState<{ key: string; items: QuestionBrief[]; next: number | null }>(
    () => restored("questions.more") ?? { key: "", items: [], next: null });
  useEffect(() => { if (extra.items.length) keep("questions.more", extra); }, [extra]);
  const key = [scope, sort, t, community, field, tag, q].join("|");
  // Cached per filter (instant back-navigation), refreshed when older than a few seconds and after any change.
  const page = useQuery(["questions", "list", key], () => questions.list({ ...filters, limit: 20 }), { staleMs: 5000 });
  const more = extra.key === key ? extra : { key, items: [], next: page.data?.next_cursor ?? null };
  const [moreBusy, setMoreBusy] = useState(false);
  const [moreErr, setMoreErr] = useState<string | null>(null);
  async function loadMore() {
    if (more.next == null || moreBusy) return;
    setMoreErr(null);
    setMoreBusy(true);
    try {
      const r = await questions.list({ ...filters, cursor: more.next, limit: 20 });
      setExtra({ key, items: [...more.items, ...r.items], next: r.next_cursor });
    } catch (e) {
      setMoreErr(errText(e, "Could not load more. Try again."));
    } finally {
      setMoreBusy(false);
    }
  }
  const sentinel = useInfiniteScroll({ onLoadMore: loadMore, hasMore: more.next != null && !moreErr, loading: moreBusy });
  const seen = new Set<string>();
  const items = [...(page.data?.items ?? []), ...more.items].filter((x) => !seen.has(x.id) && seen.add(x.id));
  const askHref = community ? `/questions/ask?c=${encodeURIComponent(community)}` : "/questions/ask";
  const filtered = !!(community || field || tag || q);
  // A community page says its name in the top bar (M51) and goes back to all of Q&A; its header card says the rest.
  const cinfo = useQuery(["questions", "community", community || "-"], () => (community ? questions.community(community) : Promise.resolve(null)));
  const [searching, setSearching] = useState(!!q);
  // Phones: search sits in the top bar's action slot (D3), so the chip row below the tabs has the full width.
  useTopBarAction(<IconButton label="Search questions" icon={SEARCH_ICON} onClick={() => setSearching(true)} />, "q-search");
  // An empty tab with nothing to narrow shows no sort or filter controls (M42).
  const bare = !!page.data && !page.error && items.length === 0 && !filtered && sort === "hot";
  const refresh = () => new Promise<void>((done) => { page.reload(); setExtra({ key: "", items: [], next: null }); setTimeout(done, 400); });

  return (
    <div className="q-layout">
      <div className="q-main">
        <div className="q-head">
          <PageHeader title="Q&A" subtitle="Ask the network anything open-ended. Vote up what helps, discuss in threads."
            topBarTitle={community ? (cinfo.data?.name ?? "Community") : undefined}
            back={community ? { href: "/questions", label: "Q&A" } : undefined}
            actions={<Link className="btn btn-primary q-ask-desk" href={askHref}>Ask a question</Link>} />
        </div>
        {community && <CommunityHeader key={community} slug={community} />}
        <Tabs base="qscope" label="Which questions" sticky className="q-scope"
          items={QUESTION_SCOPES.map((s) => ({ id: s.id, label: s.label }))} value={scope}
          onChange={(id) => go({ scope: id === "all" ? null : id })} />
        {(!bare || searching) && (
          <div className={`q-toolbar${searching ? " is-searching" : ""}`}>
            {!searching && <SortControl sort={sort} t={t} onSort={(s) => go({ sort: s === "hot" ? null : s, t: null })} onWindow={(w) => go({ t: w })} />}
            {!searching && !community && <div className="q-chips-mobile"><CommunityChips active={community} onPick={(c) => go({ c: c || null })} /></div>}
            <SearchToggle initial={q} onSearch={(v) => go({ q: v || null })} open={searching} onOpen={setSearching} />
          </div>
        )}
        {(field || tag || q) && (
          <p className="q-filter small" aria-live="polite">
            <span>Showing {field && <strong>{field.replace(/-/g, " ")}</strong>} {tag && <strong>#{tag}</strong>} {q && <>matching “{q}”</>}</span>
            <button type="button" className="q-linkbtn" onClick={() => go({ field: null, tag: null, q: null })}>Clear</button>
          </p>
        )}
        <TabPanel base="qscope" id={scope} className="q-panel">
          <PullToRefresh onRefresh={refresh}>
            {page.error ? (
              <ErrorState message={page.error} onRetry={page.reload} />
            ) : page.loading || !page.data ? (
              <QuestionCardSkeleton />
            ) : page.data.needs_fields ? (
              <EmptyState glyph="question" title="Nothing to show here yet"
                text="Join a community, or add your fields to your profile, to fill this list."
                actions={[{ label: "Browse communities", href: "/questions/communities" }, { label: "Add fields to your profile", href: "/profile" }]} />
            ) : items.length === 0 ? (
              <Empty scope={scope} filtered={filtered} sort={sort} askHref={askHref} onClear={() => go({ c: null, field: null, tag: null, q: null })} />
            ) : (
              <section className="q-list" aria-label="Questions">
                {items.map((x) => <QuestionCard key={x.id} q={x} />)}
                {more.next != null && (
                  <>
                    <div ref={sentinel} aria-hidden="true" />
                    {moreBusy ? <QuestionCardSkeleton count={2} />
                      : <button type="button" className="btn q-more" onClick={loadMore}>Load more</button>}
                  </>
                )}
                {moreErr && <ErrorState message={moreErr} onRetry={loadMore} compact />}
                {more.next == null && items.length > 4 && <p className="q-end small muted">You are all caught up</p>}
              </section>
            )}
          </PullToRefresh>
        </TabPanel>
      </div>
      <aside className="q-rail" aria-label="Communities">
        <CommunityRail active={community} onPick={(c) => go({ c: c || null })} />
      </aside>
      <Fab label="Ask a question" icon="new" href={askHref} className="q-fab" />
    </div>
  );
}

function Empty({ scope, filtered, sort, askHref, onClear }: { scope: Scope; filtered: boolean; sort: QuestionSort; askHref: string; onClear: () => void }) {
  const ask: StateAction = { label: "Ask a question", href: askHref };
  if (filtered) {
    return <EmptyState glyph="seek" title="No questions match" text="Try fewer filters, or ask the first one."
      actions={[ask, { label: "Clear filters", onClick: onClear }]} />;
  }
  if (sort === "unanswered") {
    return <EmptyState glyph="answer" title="Every question has an answer" text="Nothing is waiting for a reply here right now."
      actions={[{ label: "See what's hot", href: "/questions" }]} />;
  }
  switch (scope) {
    case "home":
      return <EmptyState glyph="group" title="Your communities are quiet" text="Join a few communities, or add research fields to your profile, to fill this tab."
        actions={[{ label: "Browse communities", href: "/questions/communities" }, ask]} />;
    case "following":
      return <EmptyState glyph="ear" title="You follow no questions yet" text="Follow a question to see it here when it gets new answers."
        actions={[{ label: "Browse all questions", href: "/questions" }]} />;
    case "saved":
      return <EmptyState glyph="shelf" title="Nothing saved yet" text="Tap Save on a question to keep it here. Only you see what you save."
        actions={[{ label: "Browse all questions", href: "/questions" }]} />;
    case "mine":
      return <EmptyState glyph="question" title="You haven't asked anything yet" text="Open-ended is welcome. You can ask anonymously."
        actions={[ask]} />;
    default:
      return <EmptyState glyph="question" title="No questions yet" text="Be the first to ask the network something." actions={[ask]} />;
  }
}
