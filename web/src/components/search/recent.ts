import { MIN_QUERY } from "@/lib/api/search";

/** Waits this long after the last key before searching. */
export const DEBOUNCE_MS = 150;
const MAX_RECENT = 6;
// Recent searches live in memory only: gone on reload, never written to storage or sent anywhere.
let recent: string[] = [];

export function rememberSearch(q: string): string[] {
  if (q.length >= MIN_QUERY) recent = [q, ...recent.filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, MAX_RECENT);
  return recent;
}
export function recentSearches(): string[] { return recent; }
export function clearRecentSearches(): void { recent = []; }
