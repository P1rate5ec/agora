"use client";
import { useCallback, useRef } from "react";
import { useApi, type ApiState } from "@/lib/useApi";

export const PAGE = 20;
export interface Paged<T> extends Pick<ApiState<T[]>, "data" | "error" | "loading" | "fetching" | "reload"> { more: () => void; hasMore: boolean }

/** A list the API gives in pages, newest first. "Show more" and a reload after an action both keep the rows already on
 * screen: every page opened so far is read again. `idOf` drops a row that moved to the next page meanwhile. */
export function usePaged<T>(load: (offset: number, limit: number) => Promise<T[]>, deps: unknown[], idOf: (row: T) => string): Paged<T> {
  const pages = useRef(1);
  const last = useRef<unknown[]>(deps);
  const state = useApi(async () => {
    if (last.current.length !== deps.length || last.current.some((d, i) => !Object.is(d, deps[i]))) pages.current = 1;
    last.current = deps;
    const got = await Promise.all(Array.from({ length: pages.current }, (_, i) => load(i * PAGE, PAGE)));
    return { rows: [...new Map(got.flat().map((r) => [idOf(r), r])).values()], end: (got[got.length - 1]?.length ?? 0) < PAGE };
  }, deps);
  const { data, error, loading, fetching, reload } = state;
  const more = useCallback(() => { pages.current += 1; reload(); }, [reload]);
  return { data: data?.rows, error, loading, fetching, reload, more, hasMore: !!data && !data.end };
}

/** The button under a paged list; nothing when everything is shown. */
export function ShowMore({ list }: { list: Pick<Paged<unknown>, "more" | "hasMore" | "fetching"> }) {
  if (!list.hasMore) return null;
  return (
    <div className="row" style={{ justifyContent: "center" }}>
      <button type="button" className="btn" disabled={list.fetching} onClick={list.more}>{list.fetching ? "Loading…" : "Show more"}</button>
    </div>
  );
}
