/** Mock of /v1/raceradar (services/agora/modules/raceradar/router.py): one alert and one open match for g_bayes. */
import type { Alert, Draft, Match } from "../raceradar";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
let drafts: Draft[] = [];
let alerts: (Alert & { group_id: string })[] = [];
let matches: (Match & { group_id: string })[] = [];
let n = 0;

export function resetRaceradar(): void {
  n = 1;
  const day = (d: number) => new Date(Date.now() + d * 86_400_000).toISOString();
  drafts = [{ id: "fp_1", group_id: "g_bayes", label: "Hierarchical priors draft", categories: ["stat.ME", "stat.ML"], blind: true,
    active: true, keyword_count: 84, created_at: day(-12), needs_adding_again: false }];
  alerts = [{ id: "al_1", group_id: "g_bayes", draft_label: "Hierarchical priors draft", label: "Partial pooling for sparse ecological counts",
    why: ["hierarchical", "pooling", "posterior", "sparse"], dismissed: false, created_at: day(-1),
    paper: { title: "Partial pooling for sparse ecological counts", authors: ["R. Mbeki", "T. Sato"], year: 2026, url: "https://arxiv.org/abs/2612.01234" } }];
  matches = [{ id: "ov_1", group_id: "g_bayes", status: "pending", detected_at: day(-2), window_ends_at: day(12),
    draft_label: "Hierarchical priors draft", your_consent: null }];
}
resetRaceradar();

export function raceradarMock(method: string, raw: string, body: unknown, _me: string, given: Record<string, unknown>): Result {
  if (!raw.startsWith("/raceradar/")) return { hit: false };
  const [path = "", qs = ""] = raw.split("?");
  const query: Record<string, unknown> = { ...Object.fromEntries(new URLSearchParams(qs)), ...given };
  const ok = (out: unknown): Result => ({ hit: true, out });
  const b = (body ?? {}) as Record<string, unknown>;
  let m: RegExpMatchArray | null;
  if (path === "/raceradar/config") {
    return ok({ min_words: 25, min_matched_words: 40, max_words: 600, max_pairs: 900, max_drafts: 10, max_matched_drafts: 3,
      match_after_days: 2, consent_days: 14, preprints_live: false, disclaimer: "" });
  }
  if ((m = path.match(/^\/raceradar\/groups\/([^/]+)\/fingerprints$/))) {
    const g = m[1]!;
    if (method === "GET") return ok(drafts.filter((d) => d.group_id === g));
    const d: Draft = { id: `fp_${++n}`, group_id: g, label: String(b.label ?? ""), categories: (b.categories as string[]) ?? [],
      blind: !!b.blind, active: true, keyword_count: (b.keyword_hashes as string[]).length, created_at: new Date().toISOString() };
    drafts.unshift(d);
    return ok(d);
  }
  if ((m = path.match(/^\/raceradar\/fingerprints\/([^/]+)$/))) {
    const found = drafts.find((d) => d.id === m![1]);
    if (!found) return { hit: true, status: 404, error: "draft not found" };
    drafts = drafts.filter((d) => d !== found);
    return ok(found);
  }
  if ((m = path.match(/^\/raceradar\/groups\/([^/]+)\/alerts$/))) {
    const dismissed = String(query.dismissed) === "true";
    const rows = alerts.filter((a) => a.group_id === m![1] && a.dismissed === dismissed);
    return ok({ alerts: rows, total: rows.length,
      disclaimer: "No alert does not mean nobody is working on this: Race Radar only sees groups and preprints it knows about, and only when they are close enough." });
  }
  if ((m = path.match(/^\/raceradar\/alerts\/([^/]+)\/dismiss$/))) {
    const a = alerts.find((x) => x.id === m![1]);
    if (!a) return { hit: true, status: 404, error: "alert not found" };
    a.dismissed = !!b.dismissed;
    return ok(a);
  }
  if ((m = path.match(/^\/raceradar\/groups\/([^/]+)\/overlaps$/))) return ok(matches.filter((x) => x.group_id === m![1]));
  if ((m = path.match(/^\/raceradar\/groups\/([^/]+)\/overlaps\/([^/]+)\/consent$/))) {
    const x = matches.find((o) => o.id === m![2] && o.group_id === m![1]);
    if (!x) return { hit: true, status: 404, error: "match not found" };
    x.your_consent = !!b.agree;
    if (!b.agree) x.status = "declined";
    return ok(x);
  }
  return { hit: false };
}
