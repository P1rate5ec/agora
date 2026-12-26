"use client";
/** Cursor paging for the feed lists (services feed/paging.py). Home pages with the engine's own cursor; For you with
 * `fy1.*` snapshot cursors that expire (410 `cursor_expired`: start again from the top, quietly). A page can come back
 * with few or no items while it still carries a cursor (posts hidden from this member are dropped after paging), so a
 * load keeps going until it has items or the cursor is null, up to a few pages at a time. */
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, isAbortError } from "@/lib/api/http";
import type { FeedStatus, Timeline } from "@/lib/api/feed";
import { keep, restored } from "@/lib/feed/restore";

/** Pages read in one go while they come back empty with a cursor (then the member can ask for more). */
export const MAX_EMPTY_PAGES = 4;

/** The API says `{detail: {code: "cursor_expired"}}` with a 410; from a feed list any 410 means the same thing. */
export function isCursorExpired(e: unknown): boolean {
  return e instanceof ApiError && e.status === 410;
}

/** The feed engine turned the request down once (503 `feed_retry`): try again in a moment, nothing to reconnect. */
export function isFeedRetry(e: unknown): boolean {
  if (!(e instanceof ApiError) || e.status !== 503) return false;
  const code = (x: unknown) => (x && typeof x === "object" ? (x as { code?: unknown }).code : undefined);
  return code(e.body) === "feed_retry" || code(e.detail) === "feed_retry";
}

export type FetchPage = (cursor: string | null) => Promise<Timeline>;

/** Reads from `cursor` until a page has items or the cursor runs out (at most MAX_EMPTY_PAGES pages). */
export async function readUntilItems(fetchPage: FetchPage, cursor: string | null): Promise<{ page: Timeline; items: FeedStatus[]; next: string | null }> {
  let page = await fetchPage(cursor);
  const items = [...page.items];
  let next = page.next_max_id ?? null;
  // A cursor that does not move would read the same page again: treat it as the end.
  if (next !== null && next === cursor) next = null;
  for (let n = 1; items.length === 0 && next && n < MAX_EMPTY_PAGES; n++) {
    const at: string = next;
    page = await fetchPage(at);
    items.push(...page.items);
    next = page.next_max_id ?? null;
    if (next === at) next = null;
  }
  return { page, items, next };
}

export interface PagedFeed {
  /** Everything loaded so far, as one timeline (meta from the first page). */
  data: Timeline | undefined;
  error: string | null;
  loading: boolean;
  fetching: boolean;
  /** Start again from the first page (quietly: the current list stays until the new one is in). */
  reload: () => void;
  /** A next page exists (the cursor is not null). */
  hasMore: boolean;
  loadingMore: boolean;
  /** Loading the next page failed; the list so far stays. */
  moreError: string | null;
  loadMore: () => void;
}

const keyOf = (s: FeedStatus) => s.timeline_id ?? s.id;
const message = (e: unknown) => (e instanceof Error && e.message ? e.message : "Could not load the feed.");

/** A paged feed list. `fetchPage(null)` is the first page. `enabled: false` loads nothing (a tab not shown yet).
 * `keepAs` names the list, so that Back to it shows the same posts at once (lib/feed/restore). */
export function usePagedFeed(fetchPage: FetchPage, deps: unknown[] = [], { enabled = true, keepAs }: { enabled?: boolean; keepAs?: string } = {}): PagedFeed {
  const [was] = useState(() => (keepAs ? restored<{ data: Timeline; cursor: string | null }>(keepAs) : undefined));
  const [data, setData] = useState<Timeline | undefined>(was?.data);
  const [error, setError] = useState<string | null>(null);
  const [fetching, setFetching] = useState(enabled && !was);
  const [cursor, setCursor] = useState<string | null>(was?.cursor ?? null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const gen = useRef(0);
  const fetcher = useRef(fetchPage);
  useEffect(() => { fetcher.current = fetchPage; });
  const [tick, setTick] = useState(0);
  const dataRef = useRef<Timeline | undefined>(undefined);
  const inFlight = useRef<string | null>(null);
  useEffect(() => { dataRef.current = data; });
  useEffect(() => { if (keepAs && data) keep(keepAs, { data, cursor }); }, [keepAs, data, cursor]);

  useEffect(() => {
    if (!enabled || (was && tick === 0)) return;  // shown from the kept copy until reloaded
    const id = ++gen.current;
    readUntilItems((c) => fetcher.current(c), null).then(({ page, items, next }) => {
      if (id !== gen.current) return;
      setData({ ...page, items });
      setCursor(next);
      setError(null);
      setMoreError(null);
    }, (e: unknown) => {
      if (id !== gen.current || isAbortError(e)) return;
      setError(message(e));
    }).finally(() => {
      if (id !== gen.current) return;
      setFetching(false);
      setLoadingMore(false);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- deps are the caller's
  }, [enabled, tick, ...deps]);

  const reload = useCallback(() => { setFetching(true); setTick((n) => n + 1); }, []);

  const loadMore = useCallback(() => {
    // `inFlight` also covers two calls in one tick (before `loadingMore` re-renders): they would read one page twice.
    if (!cursor || loadingMore || fetching || inFlight.current === cursor) return;
    const id = gen.current;
    inFlight.current = cursor;
    setLoadingMore(true);
    setMoreError(null);
    readUntilItems((c) => fetcher.current(c), cursor).finally(() => { inFlight.current = null; }).then(({ items, next }) => {
      if (id !== gen.current) return;
      const have = new Set((dataRef.current?.items ?? []).map(keyOf));
      const added = items.filter((s) => !have.has(keyOf(s)));
      setData((d) => {
        if (!d) return d;
        const known = new Set(d.items.map(keyOf));
        return { ...d, items: [...d.items, ...added.filter((s) => !known.has(keyOf(s)))] };
      });
      // A cursor that did not move, or a page whose posts are all already shown, would loop forever (the sentinel
      // stays on screen): stop there. Pages left empty by hidden posts keep going while the cursor moves.
      setCursor(next === cursor || (items.length > 0 && added.length === 0) ? null : next);
      setLoadingMore(false);
    }, (e: unknown) => {
      if (id !== gen.current || isAbortError(e)) return;
      if (isCursorExpired(e)) { reload(); return; }  // the list changed: start again from the top, no message
      setMoreError(message(e));
      setLoadingMore(false);
    });
  }, [cursor, loadingMore, fetching, reload]);

  return {
    data: enabled ? data : undefined, error: enabled ? error : null, loading: enabled && data === undefined && error === null,
    fetching: enabled && (fetching || (data === undefined && error === null)), reload, hasMore: !!cursor && !!data, loadingMore, moreError, loadMore,
  };
}
