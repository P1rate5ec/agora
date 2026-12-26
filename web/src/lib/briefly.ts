/**
 * Server-rendered public pages read the API again after `seconds` at most. Not Next's own fetch cache: that one stores
 * only 200 answers and keeps serving the old copy when the next answer is a 404, so a page that was closed, taken down,
 * erased or switched off would stay public for good.
 */
const MAX_KEPT = 500;
const kept = new Map<string, { until: number; value: Promise<unknown> }>();

/** The JSON at `url`, or null for a 404. Any other failure is thrown and not kept. */
export function readBriefly<T>(url: string, seconds: number, now = Date.now()): Promise<T | null> {
  const hit = kept.get(url);
  if (hit && hit.until > now) return hit.value as Promise<T | null>;
  const value = fetch(url, { cache: "no-store" }).then(async (res) => {
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`the API answered ${res.status}`);
    return (await res.json()) as T;
  });
  kept.delete(url);
  if (kept.size >= MAX_KEPT) kept.delete(kept.keys().next().value!);
  const entry = { until: now + seconds * 1000, value };
  kept.set(url, entry);
  value.catch(() => { if (kept.get(url) === entry) kept.delete(url); });
  return value;
}
/** For tests. */
export function forgetBrief(): void { kept.clear(); }
