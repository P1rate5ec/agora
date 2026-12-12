/** Mock of services/agora/modules/search/router.py: believable results over a small fixed set. */
import type { ResultType, SearchResult } from "../search";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
type Doc = Omit<SearchResult, "score" | "snippet"> & { text: string };

const DOCS: Doc[] = [
  { type: "people", id: "u_lin", title: "Lin Haoran", url: "/profile/u_lin", text: "Applied mathematician working on stochastic PDEs and reaction-diffusion systems. Pattern formation, Turing instabilities." },
  { type: "people", id: "u_sofia", title: "Sofía Ramírez", url: "/profile/u_sofia", text: "Single-cell biologist. Looking for help with Bayesian stats for sparse count data." },
  { type: "people", id: "u_kwame", title: "Kwame Mensah", url: "/profile/u_kwame", text: "Physicist turned climate data scientist. Extreme events, machine learning." },
  { type: "people", id: "u_li", title: "Li Wei", url: "/profile/u_li", text: "Oceanographer: mixed-layer physics and float data." },
  { type: "people", id: "u_mira", title: "Mira Castell", url: "/profile/u_mira", text: "Marine biologist studying plankton blooms and ocean warming with field data." },
  { type: "groups", id: "g_bayes", title: "Bayesian Methods Reading Group", url: "/chats/g_bayes", member: true, state: "member", text: "Weekly paper discussion on Bayesian methods across fields." },
  { type: "groups", id: "g_plankton", title: "Plankton Modelling", url: "/chats/g_plankton", member: true, state: "member", text: "Models, data and code for plankton ecology." },
  { type: "groups", id: "g_open_climate", title: "Open Climate Data Circle", url: "/join/g_open_climate", member: false, state: "none", text: "Anyone can ask to join: sharing cleaned climate datasets and scripts." },
  { type: "posts", id: "s1", title: "Post by Ada Okafor", url: "/home?status=s1", text: "Preprint out! Bloom timing shifts by ~9 days per degree of warming. Feedback welcome." },
  { type: "posts", id: "s2", title: "Post by Lin Haoran", url: "/home?status=s2", text: "Does anyone have a clean Julia implementation of an IMEX scheme for stiff reaction terms?" },
  { type: "posts", id: "s3", title: "Post by Sofía Ramírez", url: "/home?status=s3", text: "Our lab is starting a reading group on hierarchical Bayesian models for single-cell counts. Ecologists welcome!" },
  { type: "questions", id: "q_bloom", title: "How do you separate bloom timing from sensor drift in satellite chlorophyll?", url: "/questions/q_bloom", text: "We see a 9 day shift per degree but worry about drift. 3 answers." },
  { type: "papers", id: "10.5555/agora.0001", title: "Warming shifts phytoplankton bloom phenology in the North Atlantic", url: "https://doi.org/10.5555/agora.0001", year: 2025, doi: "10.5555/agora.0001", mine: true, text: "We combine agent-based simulation with satellite chlorophyll data to measure bloom timing under warming." },
  { type: "papers", id: "10.5555/agora.0002", title: "Bayesian calibration of individual-based plankton models", url: "https://doi.org/10.5555/agora.0002", year: 2023, doi: "10.5555/agora.0002", mine: true, text: "Calibrating individual-based models with Bayesian inference." },
  { type: "papers", id: "10.5555/agora.0101", title: "Noise-induced Turing patterns on growing domains", url: "https://doi.org/10.5555/agora.0101", year: 2024, doi: "10.5555/agora.0101", mine: false, text: "Stochastic reaction-diffusion and pattern formation on growing domains." },
  { type: "messages", id: "m1", title: "Bayesian Methods Reading Group · Lin Haoran", url: "/chats/g_bayes", text: "Week 3: let's read the paper on hierarchical priors for sparse counts." },
  { type: "messages", id: "m2", title: "Plankton Modelling · Kwame Mensah", url: "/chats/g_plankton", text: "I pushed the bloom detection script, the warming scenarios run in about 5 minutes." },
  { type: "messages", id: "m3", title: "Direct message · Sofía Ramírez", url: "/chats", text: "Thanks for the Bayesian tips! Could we meet Thursday?" },
];
const TYPES: ResultType[] = ["people", "groups", "posts", "questions", "papers", "messages"];

function snippet(text: string, q: string): string {
  if (text.length <= 160) return text;
  const i = text.toLowerCase().indexOf(q);
  const start = Math.max(0, i - 50);
  return `${start > 0 ? "…" : ""}${text.slice(start, start + 160)}${start + 160 < text.length ? "…" : ""}`;
}

function score(d: Doc, q: string): number {
  const t = d.title.toLowerCase();
  if (t === q) return 1;
  if (t.startsWith(q)) return 0.9;
  if (t.split(/\s+/).some((w) => w.startsWith(q))) return 0.8;
  if (t.includes(q)) return 0.7;
  return d.text.toLowerCase().includes(q) ? 0.5 : 0;
}

export function searchMock(method: string, path: string, _body: unknown, _me: string, query: Record<string, unknown>): Res {
  if (method !== "GET" || path !== "/search") return { hit: false };
  const q = String(query.q ?? "").trim().replace(/\s+/g, " ");
  const type = String(query.type ?? "all");
  const limit = Math.min(50, Math.max(1, Number(query.limit ?? 20) || 20));
  if (q.toLowerCase() === "error") return { hit: true, out: null, status: 500, error: "Search had a problem. Try again in a moment." };
  if (![...TYPES, "all"].includes(type)) return { hit: true, out: null, status: 422, error: "Type: unknown search type" };
  const kinds = type === "all" ? TYPES : [type as ResultType];
  const out = { query: q, type, results: [] as SearchResult[], counts: Object.fromEntries(kinds.map((k) => [k, 0])),
    totals: {} as Record<string, { count: number; more: boolean }>, unavailable: {} };
  // One two-letter word: whole-word name match on people only (review L2); anything else under 3 characters: nothing.
  if (q.length === 2 && /^\p{L}{2}$/u.test(q)) {
    if (type !== "all" && type !== "people") return { hit: true, out };
    const hits = DOCS.filter((d) => d.type === "people" && d.title.toLowerCase().split(/\s+/).includes(q.toLowerCase()))
      .map(({ text, ...rest }) => ({ ...rest, score: 1, snippet: snippet(text, q.toLowerCase()) }));
    out.results.push(...hits);
    out.counts.people = hits.length;
    out.totals.people = { count: hits.length, more: false };
    return { hit: true, out };
  }
  if (q.length < 3) return { hit: true, out };
  // "busy …" stands for a member who used up the people-search limit (limits.take_people).
  const resting = q.toLowerCase().startsWith("busy");
  if (resting && type === "people") return { hit: true, out: null, status: 429, error: "You are searching for people very fast. Wait a minute and try again." };
  const ql = q.toLowerCase();
  const per = type === "all" ? Math.min(limit, 5) : limit;
  for (const k of kinds) {
    if (k === "people" && resting) { (out.unavailable as Record<string, string>).people = "You are searching for people very fast. Wait a minute and try again."; continue; }
    const all = DOCS.filter((d) => d.type === k)
      .map((d) => ({ d, s: score(d, ql) }))
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s);
    // "bayes" pretends to be a popular word: people bucket at 20+, other types count past the page.
    const busy = ql.startsWith("bayes");
    out.totals[k] = k === "people" ? (busy ? { count: 20, more: true } : { count: all.length, more: false })
      : { count: busy ? all.length + 37 : all.length, more: false };
    const found = all
      .slice(0, per)
      .map(({ d: { text, ...rest }, s }) => ({ ...rest, score: s, snippet: (rest.type === "papers" && rest.year ? `${rest.year} · ` : "") + snippet(text, ql) }));
    out.counts[k] = found.length;
    out.results.push(...found);
  }
  out.results.sort((a, b) => b.score - a.score);
  return { hit: true, out };
}
