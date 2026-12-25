// Visual check in MOCK mode (NEXT_PUBLIC_API_MOCK=1): opens each live-core screen at 360, 768, 1280 and 1680 px in the
// three themes, saves one screenshot per combination and measures what a picture can hide:
//   V1  horizontal scroll at any width;
//   V2  crushed controls: a short button, tab or chip label broken over two lines, or text cut off inside its button;
//   V3  text contrast (WCAG AA: 4.5:1, or 3:1 for large text), with every translucent layer behind the text blended;
//   V4  two empty states on one screen;
//   V5  text under 11 px, and reading text (post bodies, answers, legal and help prose) under 16 px or with lines
//       closer than 1.5;
//   V6  touch targets under 44 px on phone and tablet widths (text links in a line of text are exempt).
// It is for looking at the pictures and is NOT part of the required checks (docs/TESTING.md).
//
//   cd web && NEXT_PUBLIC_API_MOCK=1 npx next dev -p 3100
//   AGORA_SMOKE_WEB_URL=http://localhost:3100 AGORA_VISUAL_SHOTS=/tmp/shots node e2e/visual.mock.mjs
// AGORA_VISUAL_ROUTES (comma list), AGORA_VISUAL_WIDTHS, AGORA_VISUAL_THEMES (dark,light,sumi), AGORA_VISUAL_FULL=1
// (whole page instead of the first screenful), AGORA_VISUAL_TAG (prefix for the file names, e.g. before / after),
// AGORA_VISUAL_DPR=2 (sharper pictures), AGORA_SMOKE_CHROMIUM (an installed browser). Exit code = number of screens with a problem.
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { staffOn } from "./staff-mock.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const SHOTS = process.env.AGORA_VISUAL_SHOTS || "";
const TAG = process.env.AGORA_VISUAL_TAG ? `${process.env.AGORA_VISUAL_TAG}_` : "";
const list = (name, all) => (process.env[name] ? process.env[name].split(",") : all);
/** name = address. `?mock=firstday` is a member who joined a minute ago (src/lib/api/mock/onboarding.ts). */
const SCREENS = {
  landing: "/?mock=signedout", signin: "/signin?mock=signedout", terms: "/terms", help: "/help",
  onboarding: "/onboarding?mock=new",
  "home-new": "/home?mock=firstday", home: "/home", post: "/home/post/s1",
  "discover-new": "/discover?mock=firstday", discover: "/discover",
  "requests-new": "/requests?mock=firstday", requests: "/requests",
  questions: "/questions", question: "/questions/q_bloom", ask: "/questions/ask",
  "chats-new": "/chats?mock=firstday", chats: "/chats", chat: "/chats/g_bayes", groups: "/groups/explore",
  "notifications-new": "/notifications?mock=firstday", notifications: "/notifications",
  "profile-new": "/profile?mock=firstday", profile: "/profile", person: "/profile/u_lin", "profile-edit": "/profile/edit",
  search: "/search?q=plankton", settings: "/settings", "chat-open": "/chats/open?at=narrow/dm/12,99-group",
  // Screens behind a step: [address, what to do there].
  connect: ["/discover", async (p) => {
    await p.locator(".dc-connect-btn").first().click();
    await p.getByRole("button", { name: "What caught your eye" }).click();
  }],
  "connect-wait": ["/requests", async (p) => {
    await withdraw(p);
    await p.getByRole("button", { name: /^Connect/ }).first().click();
    await p.getByRole("button", { name: "Send request" }).click();
    await p.getByText(/You can ask again on/).first().waitFor();
  }],
  "post-link": ["/home", async (p) => {
    const fab = p.locator(".kit-fab");
    if (await fab.isVisible()) await fab.click();
    const box = p.locator("textarea:visible").first();
    await box.fill("The preprint is up: https://example.org/preprints/2026/bloom-timing-under-warming-supplement.pdf Comments welcome.");
    await p.getByRole("button", { name: "Post", exact: true }).last().click();
    await p.locator(".pc-body a").first().waitFor();
  }],
  "anon-reply": ["/questions/q_bloom", async (p) => {
    const write = async () => p.locator(".q-answer-cta").click();
    await write();
    await p.locator("textarea:visible").first().fill("We fit the drift per mission and keep the offset as a random effect.");
    await p.getByRole("switch", { name: /Post anonymously/ }).or(p.getByRole("checkbox", { name: /Post anonymously/ })).first().click();
    await p.locator(".q-composer-acts .btn-primary").click();
    await p.locator(".q-composer-acts").waitFor({ state: "detached" });
    await write();
    await p.locator(".q-anon-choice").waitFor();
  }],
  "staff-freeze": ["/moderation?tab=member", async (p) => {
    await p.getByLabel("Member id").fill("u_lin");
    await p.getByRole("button", { name: "Open tools" }).click();
    await p.getByText("Emergency freeze").first().scrollIntoViewIfNeeded();
  }, staffOn],
  "staff-evidence": ["/moderation?tab=evidence", null, staffOn],
};
/** Take back the request to Kwame and open their profile: asking again meets the waiting period, as on the server. */
async function withdraw(p) {
  await p.getByRole("tab", { name: /^Sent/ }).click();
  await p.getByRole("button", { name: /^Withdraw/ }).first().click();
  const sure = p.getByRole("dialog").getByRole("button", { name: /^Withdraw/ });
  if (await sure.isVisible().catch(() => false)) await sure.click();
  await p.waitForTimeout(400);
  await p.evaluate(() => window.next.router.push("/profile/u_kwame"));
  await p.waitForURL("**/profile/u_kwame");
}
const ROUTES = list("AGORA_VISUAL_ROUTES", Object.keys(SCREENS));
const WIDTHS = list("AGORA_VISUAL_WIDTHS", ["360", "768", "1280", "1680"]).map(Number);
const THEMES = list("AGORA_VISUAL_THEMES", ["dark", "light", "sumi"]);
const HEIGHT = { 360: 780, 768: 1024, 1280: 800, 1680: 1000 };
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

/** Runs in the page. Returns the problems and the lowest contrast found. */
const MEASURE = ({ touch }) => {
  const out = [];
  const shown = (el) => {
    if (el.closest(".sr-only, [hidden], [aria-hidden='true'], [inert], nextjs-portal, noscript, script, style")) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none" || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && r.right > 0 && r.left < window.innerWidth;
  };
  const desc = (el) => {
    const cls = typeof el.className === "string" && el.className.trim() ? `.${el.className.trim().split(/\s+/).slice(0, 2).join(".")}` : "";
    return `${el.tagName.toLowerCase()}${cls} "${(el.getAttribute("aria-label") || el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 32)}"`;
  };
  // V1
  if (document.documentElement.scrollWidth > window.innerWidth) out.push(`V1 sideways scroll: ${document.documentElement.scrollWidth} px in ${window.innerWidth}`);
  // A control past the right edge, unless it sits in a row that scrolls by itself.
  for (const el of document.querySelectorAll("a, button, input, select, textarea")) {
    if (!shown(el) || el.getBoundingClientRect().right <= window.innerWidth + 1) continue;
    let up = el.parentElement;
    while (up && !["auto", "scroll"].includes(getComputedStyle(up).overflowX)) up = up.parentElement;
    if (!up || up === document.body || up === document.documentElement) out.push(`V1 control past the right edge: ${desc(el)}`);
  }
  // V2
  for (const el of document.querySelectorAll("button, .btn, [role=tab], .tag, .kit-chip, .chip")) {
    if (!shown(el)) continue;
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const text = n.nodeValue.trim();
      if (!text || text.length > 18 || !shown(n.parentElement)) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      const tops = new Set([...range.getClientRects()].filter((r) => r.width > 1).map((r) => Math.round(r.top)));
      if (tops.size > 1) out.push(`V2 label broken over ${tops.size} lines: ${desc(el)}`);
      const t = range.getBoundingClientRect(), box = el.getBoundingClientRect();
      if (t.right > box.right + 1 || t.left < box.left - 1) out.push(`V2 label wider than its control: ${desc(el)}`);
    }
  }
  // V3: colours through a canvas, so color-mix(), oklch() and friends all come out as plain RGBA.
  const ctx = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
  const seen = new Map();
  const rgba = (c) => {
    if (!seen.has(c)) {
      ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = "#000"; ctx.fillStyle = c; ctx.fillRect(0, 0, 1, 1);
      const d = ctx.getImageData(0, 0, 1, 1).data;
      seen.set(c, [d[0], d[1], d[2], d[3] / 255]);
    }
    return seen.get(c);
  };
  const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  let lowest = 99;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const done = new Set();
  const small = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const el = n.parentElement;
    if (!n.nodeValue.trim() || done.has(el) || !shown(el)) continue;
    done.add(el);
    const cs = getComputedStyle(el);
    const size = parseFloat(cs.fontSize);
    if (size < 11) small.add(`V5 ${size}px text: ${desc(el)}`);
    if (el.closest(":disabled, [aria-disabled='true']") || cs.color === "rgba(0, 0, 0, 0)") continue;
    const layers = [];
    let opacity = 1, skip = false;
    for (let p = el; p; p = p.parentElement) {
      const ps = getComputedStyle(p);
      opacity *= Number(ps.opacity);
      if (ps.backgroundImage !== "none" && /url\(|gradient/.test(ps.backgroundImage)) skip = true;
      const b = rgba(ps.backgroundColor);
      if (b[3] > 0) layers.push(b);
      if (b[3] === 1) break;
    }
    if (skip) continue;
    const bg = layers.reverse().reduce((acc, l) => over(l, acc), [255, 255, 255, 1]);
    const c = rgba(cs.color);
    const fg = over([c[0], c[1], c[2], c[3] * opacity], bg);
    const r = ratio(fg, bg);
    lowest = Math.min(lowest, r);
    const large = size >= 24 || (size >= 18.66 && Number(cs.fontWeight) >= 700);
    if (r < (large ? 3 : 4.5) - 0.005) out.push(`V3 contrast ${r.toFixed(2)}: ${desc(el)}`);
  }
  out.push(...small);
  // V4
  const empties = [...document.querySelectorAll(".kit-empty:not(.kit-empty-compact), .empty")].filter(shown);
  if (empties.length > 1) out.push(`V4 ${empties.length} empty states: ${empties.map((e) => desc(e)).join(" + ")}`);
  // V5
  for (const el of document.querySelectorAll(".pc-body, .q-body, .prose p, .legal p, .chat-text, .help-body p")) {
    if (!shown(el)) continue;
    const cs = getComputedStyle(el);
    const size = parseFloat(cs.fontSize);
    if (size < 16) { out.push(`V5 reading text ${size}px: ${desc(el)}`); break; }
    if (parseFloat(cs.lineHeight) / size < 1.5) { out.push(`V5 reading line height ${(parseFloat(cs.lineHeight) / size).toFixed(2)}: ${desc(el)}`); break; }
  }
  // V6
  if (touch) for (const el of document.querySelectorAll("button, .btn, input:not([type=hidden]):not([type=file]), textarea, summary, [role=tab]")) {
    if (!shown(el) || el.disabled || (el.matches("[type=checkbox], [type=radio]") && el.closest("label"))) continue;
    const r = el.getBoundingClientRect();
    if (r.height < 43.5 || r.width < 43.5) out.push(`V6 target ${Math.round(r.width)}x${Math.round(r.height)}: ${desc(el)}`);
  }
  return { out: [...new Set(out)], lowest };
};

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
for (const theme of THEMES) {
  let lowest = 99;
  for (const width of WIDTHS) {
    const touch = width <= 860;
    for (const name of ROUTES) {
      // A context per screen: the new-member scenarios stay in the tab's storage.
      const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: HEIGHT[width] ?? 860 }, deviceScaleFactor: Number(process.env.AGORA_VISUAL_DPR) || 1, isMobile: touch, hasTouch: touch,
        reducedMotion: "reduce", colorScheme: theme === "light" ? "light" : "dark" });
      await context.addInitScript((t) => { try { localStorage.setItem("agora.theme", t); } catch { /* storage off */ } }, theme);
      const page = await context.newPage();
      let problems = [];
      try {
        const [address, act, before] = [SCREENS[name] ?? name].flat();
        if (before) await before(page);
        const res = await page.goto(`${WEB}${address}`, { waitUntil: "networkidle", timeout: 60000 });
        if (!res || res.status() >= 500) problems.push(`HTTP ${res?.status()}`);
        await page.addStyleTag({ content: "nextjs-portal{display:none!important}" });
        // The screen, not its placeholders: wait until the skeletons have given way (a screen that keeps one is reported).
        await page.waitForFunction(() => !document.querySelector("[aria-busy=true], .kit-sk"), null, { timeout: 15000 })
          .catch(() => problems.push("still loading after 15 s"));
        if (act) await act(page);
        await page.waitForTimeout(act ? 700 : 350);
        const m = await page.evaluate(MEASURE, { touch });
        problems.push(...m.out);
        lowest = Math.min(lowest, m.lowest);
        if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${TAG}${name.replace(/\W+/g, "-")}_${width}_${theme}.png`), fullPage: Boolean(process.env.AGORA_VISUAL_FULL) });
      } catch (e) {
        problems = [String(e.message || e).split("\n")[0]];
      }
      if (problems.length) {
        failed += 1;
        console.log(`LOOK ${name} ${width} ${theme}:\n  - ${problems.slice(0, 10).join("\n  - ")}${problems.length > 10 ? `\n  - … ${problems.length - 10} more` : ""}`);
      } else console.log(`ok   ${name} ${width} ${theme}`);
      await context.close();
    }
  }
  console.log(`-- ${theme}: lowest text contrast ${lowest.toFixed(2)}:1`);
}
await browser.close();
console.log(failed ? `${failed} screen(s) to look at` : "all screens clean");
process.exit(Math.min(failed, 125));
