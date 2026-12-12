"use client";
import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { isSearchType, MIN_QUERY, search, searchHref, type SearchResponse, type SearchType } from "@/lib/api/search";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { ErrorState, Skeleton, TabPanel } from "@/components/kit";
import { SearchField } from "@/components/search/SearchField";
import { SEARCH_TABS_BASE, SearchResultsView, SearchTabs } from "@/components/search/SearchResults";
import { DEBOUNCE_MS, clearRecentSearches, recentSearches, rememberSearch } from "@/components/search/recent";
import "@/styles/discover.css";

/** /search?q=&type= : one search across people, groups, posts, questions, papers and the member's own chats. */
export default function SearchPage() {
  return (
    <Suspense fallback={<Skeleton variant="row" count={4} />}>
      <Search />
    </Suspense>
  );
}

const hrefFor = (q: string, t: SearchType) => (q ? searchHref(q, t) : t === "all" ? "/search" : `/search?type=${t}`);

function Search() {
  const params = useSearchParams();
  const router = useRouter();
  const urlQ = (params.get("q") ?? "").trim();
  const raw = params.get("type");
  const type: SearchType = isSearchType(raw) ? raw : "all";
  const [text, setText] = useState(params.get("q") ?? "");
  const [q, setQ] = useState(urlQ);
  const [recents, setRecents] = useState(recentSearches);
  const input = useRef<HTMLInputElement>(null);
  const pushed = useRef(new Set<string>());

  // Debounce typing, then keep the address in step (so the page can be shared and Back works).
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [text]);
  useEffect(() => {
    if (q === urlQ) return;
    pushed.current.add(q);
    router.replace(hrefFor(q, type), { scroll: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a new query moves the address
  }, [q]);
  // A search started elsewhere (the top bar box) while this page is open.
  useEffect(() => {
    if (urlQ === q || pushed.current.has(urlQ)) return;
    pushed.current.clear();
    setText(urlQ);
    setQ(urlQ);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reacts to the address only
  }, [urlQ]);

  const res = useApi<SearchResponse | null>(
    () => (q.length >= MIN_QUERY ? search.queryQuietly(q, type) : Promise.resolve(null)), [q, type]);
  // Keep the last answer on screen (dimmed) while the next one loads, so typing never flashes empty.
  const [last, setLast] = useState<SearchResponse | null>(null);
  if (res.data && res.data !== last) setLast(res.data);
  const shown = res.data ?? (q.length >= MIN_QUERY ? last : null);
  const stale = !res.data && !!shown;

  const go = (t: SearchType) => router.replace(hrefFor(q, t));
  const submit = () => {
    const v = text.trim();
    setQ(v);
    setRecents(rememberSearch(v));
  };
  const clear = () => { setText(""); setQ(""); input.current?.focus(); };
  const pick = (v: string) => { setText(v); setQ(v); setRecents(rememberSearch(v)); };

  return (
    <div className="sr-page">
      <PageHeader title="Search" subtitle="People, groups, posts, papers and your own chats. You only see what you are allowed to see." />
      <div className="sr-sticky">
        <SearchField ref={input} value={text} onChange={setText} onSubmit={submit} onClear={clear} autoFocus={!urlQ} />
        <SearchTabs active={type} onChange={go} />
      </div>
      <TabPanel base={SEARCH_TABS_BASE} id={type}>
        <div onClickCapture={(e) => { if ((e.target as HTMLElement).closest("a")) setRecents(rememberSearch(q)); }}>
          {!q ? (
            <div className="sr-recent">
              <p className="muted sr-hint">Search for a name, a topic, a method or a paper title.</p>
              {recents.length > 0 && (
                <>
                  <h2 className="dc-section-h">Recent</h2>
                  <ul aria-label="Recent searches">
                    {recents.map((r) => <li key={r}><button type="button" className="sr-chip" onClick={() => pick(r)}>{r}</button></li>)}
                  </ul>
                  <button type="button" className="dc-quiet" style={{ alignSelf: "flex-start" }}
                    onClick={() => { clearRecentSearches(); setRecents([]); }}>Clear recent searches</button>
                </>
              )}
            </div>
          ) : q.length < MIN_QUERY ? (
            <p className="muted sr-hint">Type at least {MIN_QUERY} characters to search.</p>
          ) : res.error ? (
            <ErrorState message={`Search did not work: ${res.error}`} onRetry={res.reload} />
          ) : shown ? (
            <div className={`sr-results${stale ? " is-stale" : ""}`} aria-busy={stale}>
              <SearchResultsView data={shown} onShowType={go} onRetry={res.reload} />
            </div>
          ) : (
            <Skeleton variant="row" count={5} label="Searching" />
          )}
        </div>
      </TabPanel>
    </div>
  );
}
