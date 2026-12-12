// Matches services/agora/modules/search/router.py.
import { ApiError, http } from "./http";
import type { MembershipState } from "./groups";

export const SEARCH_TYPES = ["all", "people", "groups", "posts", "questions", "papers", "messages"] as const;
export type SearchType = (typeof SEARCH_TYPES)[number];
export type ResultType = Exclude<SearchType, "all">;

export interface SearchResult {
  type: ResultType;
  id: string;
  title: string;
  /** Plain text. Render as text (React escapes it), never as HTML. */
  snippet: string;
  /** A web route ("/profile/u_1"), or an external link for papers ("https://doi.org/..."). */
  url: string;
  score: number;
  member?: boolean;
  /** Groups only: the viewer's own membership state (member, invited, pending, removed, none). */
  state?: MembershipState;
  year?: number | null;
  doi?: string | null;
  mine?: boolean;
}

export interface SearchResponse {
  query: string;
  type: SearchType;
  results: SearchResult[];
  counts: Partial<Record<ResultType, number>>;
  /** How many match in all, per type (not limited by the page): `more` = "at least" (people are bucketed at 20, so
   * `{count: 20, more: true}` reads "20+"). Types under `unavailable` have no entry. Older servers omit it. */
  totals?: Partial<Record<ResultType, SearchTotal>>;
  /** Types that could not be searched, with a reason a member can read. */
  unavailable: Partial<Record<ResultType, string>>;
}

export interface SearchTotal { count: number; more: boolean }

/** Shorter queries return nothing (server rule, pen test #3), except one two-letter word (a whole-word name: "Li"). */
export const MIN_QUERY = 3;
/** One two-letter word: the server matches it only against whole words of members' names (people only, review L2). */
export const isShortName = (q: string) => /^\p{L}{2}$/u.test(q.trim());
/** True when the server would search this text at all. */
export const canSearch = (q: string) => q.trim().length >= MIN_QUERY || isShortName(q);
/** "20+", "7", "100+": a total as a member reads it. */
export const totalLabel = (t: SearchTotal | undefined) => (t ? `${t.count}${t.more ? "+" : ""}` : "");
/** Shown when people search is rate limited: a 429 for type people, or `people` under `unavailable` for type all. */
export const PEOPLE_RESTING = "People search is resting, try again in a minute.";

export function isSearchType(v: string | null | undefined): v is SearchType {
  return !!v && (SEARCH_TYPES as readonly string[]).includes(v);
}

/** "/search?q=...&type=..." (type left out when "all"). */
export function searchHref(q: string, type: SearchType = "all"): string {
  const qs = new URLSearchParams({ q: q.trim() });
  if (type !== "all") qs.set("type", type);
  return `/search?${qs.toString()}`;
}

export const search = {
  query: (q: string, type: SearchType = "all", limit = 20) =>
    http.get<SearchResponse>("/search", { q, type, limit }),
  /** Same, but a rate limit (429) comes back as an empty answer with the type listed under `unavailable`, so the
   * screen can show a quiet "resting" row instead of an error. */
  queryQuietly: async (q: string, type: SearchType = "all", limit = 20): Promise<SearchResponse> => {
    try {
      return await search.query(q, type, limit);
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 429) throw e;
      const kinds: ResultType[] = type === "all" ? ["people", "groups", "posts", "questions", "papers", "messages"] : [type];
      return { query: q, type, results: [], counts: {}, unavailable: Object.fromEntries(kinds.map((k) => [k, e.message])) };
    }
  },
};
