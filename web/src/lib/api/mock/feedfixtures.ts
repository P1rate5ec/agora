/** Mock feed content beyond the first screen (mock mode only): older Following posts with photos, For you picks and
 * seeded replies, so paging, photo layouts, the lightbox and the conversation view can be reviewed. Every photo is a
 * tiny inline SVG data URL (nothing is fetched from the network) with ALT text. */
import type { FeedMedia, FeedStatus } from "../feed";

const svg = (w: number, h: number, body: string, bg: string) =>
  `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}"><rect width="${w}" height="${h}" fill="${bg}"/>${body}</svg>`)}`;

/** A line chart: bloom day against temperature, with a fitted line. */
const CHART = svg(800, 500, [
  `<g stroke="#3a3550" stroke-width="1">${[100, 200, 300, 400].map((y) => `<line x1="60" x2="770" y1="${y}" y2="${y}"/>`).join("")}</g>`,
  `<line x1="60" y1="440" x2="770" y2="440" stroke="#8a84a6" stroke-width="2"/><line x1="60" y1="40" x2="60" y2="440" stroke="#8a84a6" stroke-width="2"/>`,
  `<g fill="#b59cff">${[[90, 120], [150, 150], [210, 170], [260, 160], [320, 220], [380, 240], [430, 230], [490, 300], [550, 310], [600, 330], [660, 370], [720, 380]]
    .map(([x, y]) => `<circle cx="${x}" cy="${y}" r="7"/>`).join("")}</g>`,
  `<line x1="80" y1="115" x2="740" y2="395" stroke="#5be3a8" stroke-width="4"/>`,
].join(""), "#16131f");

/** Turing spots, two parameter settings. */
const spots = (seed: number, hue: string, bg: string) => svg(600, 600, Array.from({ length: 46 }, (_, i) => {
  const x = (i * 97 + seed * 31) % 560 + 20, y = (i * 61 + seed * 17) % 560 + 20, r = 14 + ((i * 7 + seed) % 16);
  return `<circle cx="${x}" cy="${y}" r="${r}" fill="${hue}" fill-opacity="${0.55 + ((i % 4) * 0.1)}"/>`;
}).join(""), bg);

/** Plankton-like cells under a microscope. */
const cells = (seed: number) => svg(640, 480, Array.from({ length: 14 }, (_, i) => {
  const x = (i * 131 + seed * 53) % 580 + 30, y = (i * 89 + seed * 29) % 420 + 30, r = 18 + ((i * 5 + seed) % 22);
  return `<circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="#7fe0d0" stroke-width="3"/><circle cx="${x}" cy="${y}" r="${r / 3}" fill="#7fe0d0" fill-opacity="0.5"/>`;
}).join(""), "#0d2230");

/** A coarse heat map (sea-surface anomaly). */
const HEAT = svg(800, 450, Array.from({ length: 16 * 9 }, (_, i) => {
  const c = i % 16, r = Math.floor(i / 16), v = Math.sin(c / 3 + r / 2) + Math.cos(r / 1.7 - c / 5);
  const col = v > 1 ? "#ff6f91" : v > 0.3 ? "#ffb38a" : v > -0.4 ? "#3b3f6b" : v > -1 ? "#3f7fbf" : "#62c6ff";
  return `<rect x="${c * 50}" y="${r * 50}" width="49" height="49" fill="${col}"/>`;
}).join(""), "#111");

/** A tall poster (portrait), to check that the lightbox shows a whole photo. */
const POSTER = svg(600, 900, [
  `<rect x="40" y="40" width="520" height="820" rx="12" fill="none" stroke="#b59cff" stroke-width="4"/>`,
  `<g fill="#b59cff">${[160, 220, 280].map((y, i) => `<rect x="90" y="${y}" width="${420 - i * 90}" height="26" rx="6"/>`).join("")}</g>`,
  `<g fill="#5be3a8">${[420, 500, 580, 660].map((y, i) => `<rect x="90" y="${y}" width="${200 + i * 60}" height="40" rx="6" fill-opacity="0.7"/>`).join("")}</g>`,
].join(""), "#1b1726");

const photo = (id: string, url: string, description: string): FeedMedia => ({ id, type: "image", url, preview_url: url, description });

const ago = (h: number) => new Date(Date.UTC(2026, 11, 5, 10) - h * 3600_000).toISOString();
const people: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_kwame: "Kwame Mensah", u_sofia: "Sofía Ramírez",
  u_hidden: "Muted member" };
const post = (id: string, uid: string, text: string, h: number, extra: Partial<FeedStatus> = {}): FeedStatus => ({
  id, account_id: `m_${uid}`, text, created_at: ago(h), replies: 0, reblogs: 0, favourites: 0, url: null,
  author: { user_id: uid, display_name: people[uid] ?? uid }, discuss_group_id: null, visibility: "public", ...extra });

/** Posts the mock "engine" hides from this member (as if they muted the author): a page made only of these comes back
 * empty while it still carries a cursor, the case the web must keep paging through. */
export const MOCK_HIDDEN_AUTHOR = "u_hidden";

/** Older Following posts, newest first (they follow the two posts in fixtures.ts). */
export function followingArchive(): FeedStatus[] {
  return [
    post("a1", "u_kwame", "Station records 1980-2025: spring bloom day against March sea temperature. The slope holds across all 14 sites.", 9,
      { favourites: 21, reblogs: 4, replies: 0, media: [photo("ma1", CHART, "Scatter plot of bloom day against temperature with a falling fitted line: blooms come earlier in warmer years.")] }),
    post("a2", "u_lin", "Same reaction terms, two diffusion ratios. Left d = 8, right d = 20. The spots coarsen exactly where the linear analysis says.", 14,
      { favourites: 9, media: [photo("ma2", spots(1, "#b59cff", "#17121f"), "Simulated Turing pattern: many small purple spots on a dark background."),
        photo("ma3", spots(5, "#5be3a8", "#0f1a16"), "Simulated Turing pattern with fewer, larger green spots.")] }),
    post("a3", "u_kwame", "Three cruises, three plankton samples. Which one is the outlier?", 20,
      { favourites: 5, replies: 0, media: [photo("ma4", cells(1), "Microscope view of round plankton cells, sample A."),
        photo("ma5", cells(4), "Microscope view of plankton cells, sample B, more crowded."), photo("ma6", cells(9), "Microscope view of plankton cells, sample C.")] }),
    post("a4", "u_lin", "Poster for Thursday's reading group, plus the figures we will go through.", 26,
      { favourites: 3, media: [photo("ma7", POSTER, "Reading group poster: title bars in purple and four agenda items in green."),
        photo("ma8", HEAT, "Heat map of a sea-surface temperature anomaly, warm band across the middle."),
        photo("ma9", CHART, "The bloom timing scatter plot again."), photo("ma10", spots(3, "#ff9fb8", "#1d1218"), "Pink spot pattern from the same model.")] }),
    post("a5", "u_kwame", "Before/after of the gap-filled series. Please do not share outside the group yet.", 31,
      { spoiler_text: "Unpublished data", sensitive: true, favourites: 2, media: [photo("ma11", HEAT, "Heat map of the gap-filled temperature series.")] }),
    { ...post("a6", "u_sofia", "We are recruiting two ecologists for a single-cell counts reading group. First session is on zero-inflation.", 36,
      { favourites: 14, reblogs: 6 }), boosted_by: { user_id: "u_lin", display_name: "Lin Haoran" }, timeline_id: "w_a6" },
    post("a7", "u_lin", "If your IMEX step blows up, check the splitting first:\n```julia\nusing DifferentialEquations\nprob = SplitODEProblem(f_stiff!, f_nonstiff!, u0, tspan)\nsolve(prob, KenCarp4())\n```\nKenCarp4 has been the most forgiving for me.", 44,
      { favourites: 17, reblogs: 2 }),
    post("a8", "u_kwame", "Followers only: draft figure for the extremes paper, comments welcome before Friday.", 50,
      { visibility: "private", favourites: 1, media: [photo("ma12", CHART, "Draft figure: bloom day against temperature.")] }),
    post("a9", "u_ada", "Field season photos are finally sorted. Here is the mooring we lost (and found) in March.", 60,
      { favourites: 12, media: [photo("ma13", spots(7, "#62c6ff", "#0c1824"), "Abstract blue pattern standing in for a photo of an ocean mooring.")] }),
    post("a10", "u_lin", "Reminder: the stochastic PDE seminar moved to Room 2.14.", 80, { favourites: 2 }),
    ...Array.from({ length: 6 }, (_, i) => post(`h${i + 1}`, MOCK_HIDDEN_AUTHOR, "A post this member does not see.", 82 + i)),
    post("a11", "u_kwame", "Long thread incoming on why we stopped using monthly means for bloom detection. Short version: they hide the onset by up to two weeks, and the bias is not symmetric between warm and cold years.", 96,
      { favourites: 30, reblogs: 8 }),
  ];
}

/** For you picks beyond the two in fixtures.ts. */
export function forYouArchive(): FeedStatus[] {
  const why = (lead: "topic" | "match" | "recent") => ({ lead, source: lead === "recent" ? "recent" as const : "similar" as const,
    reasons: [{ code: "topic" as const, share: 0.4 }, { code: "fresh" as const, share: 0.2 }], adjustments: [] });
  return [
    { ...post("f1", "u_sofia", "Single-cell counts are zero-inflated, but often less than you think: check the hurdle before reaching for ZINB.", 8,
      { favourites: 11, media: [photo("mf1", cells(2), "Microscope-style picture of cells, illustrating single-cell counts.")] }), in_network: false, why: why("match") },
    { ...post("f2", "u_lin", "Open question: is there a clean way to estimate a diffusion ratio from one snapshot of a spot pattern?", 18,
      { favourites: 6, replies: 0 }), in_network: true, why: why("topic") },
    { ...post("f3", "u_kwame", "Dataset release: gap-filled daily SST for 14 coastal stations, CC-BY.", 40,
      { favourites: 25, reblogs: 9, media: [photo("mf2", HEAT, "Heat map preview of the released temperature dataset.")] }), in_network: true, why: why("topic") },
    { ...post("f4", "u_sofia", "Looking for a co-author with ocean-colour experience for a short methods note.", 70, { favourites: 4 }),
      in_network: false, why: why("recent") },
  ];
}

/** Replies already on the first two posts. s1 counts 4 replies and 3 are here: the fourth is from someone this member
 * muted, so the conversation view explains the difference instead of contradicting the count (review M4). */
export function seedReplies(): FeedStatus[] {
  return [
    post("r1", "u_lin", "Congrats! Is the 9 days a pooled estimate or per site?", 0.8, { in_reply_to_id: "s1", replies: 1, favourites: 3 }),
    post("r2", "u_ada", "Pooled, with a site random effect. Per-site slopes are in the supplement, figure S4.", 0.6, { in_reply_to_id: "r1", favourites: 2 }),
    post("r3", "u_kwame", "Nice. Did you try March SST instead of annual mean? Our stations showed a much tighter fit.", 0.5, { in_reply_to_id: "s1", favourites: 1 }),
    post("r4", MOCK_HIDDEN_AUTHOR, "A reply this member does not see.", 0.4, { in_reply_to_id: "s1" }),
    post("r5", "u_kwame", "OrdinaryDiffEq has a few. KenCarp4 handles stiff reaction terms well.", 3, { in_reply_to_id: "s2", favourites: 2 }),
    post("r6", "u_sofia", "Following, I need the same for a gene-network model.", 2, { in_reply_to_id: "s2" }),
  ];
}
