// "Click every button" crawl of the web app in MOCK mode (NEXT_PUBLIC_API_MOCK=1: in-memory fixtures, signed in as the
// mock member; no API, no engines). Not part of CI: a wide, slow sweep for a human to read, not a gate.
//
// For every route under web/src/app (static ones listed below, dynamic ones from fixture ids and from links found on
// the pages, breadth first), at each width (default 390 and 1280) it:
//   - opens the page and records console errors, uncaught page errors, responses >= 400, failed requests, the
//     "Page not found" screen and Next.js error text;
//   - checks layout: horizontal page overflow, visible interactive elements outside the viewport sideways,
//     interactive elements covered by something else at their centre (cannot be clicked; being scrolled under a
//     fixed or sticky bar is only counted), and focusable elements clipped away by an ancestor (invisible tab stops);
//   - clicks every visible button / tab / summary (not links: their targets are visited instead, which also finds
//     broken links), one by one, going back to a fresh copy of the page when a click navigated away and closing
//     dialogs with Escape. Actions that would pay, delete or close an account, send email or sign out are skipped and
//     listed (in mock mode they are fake, but the crawl never presses them).
// Writes crawl.json and screenshots of problems to AGORA_CRAWL_OUT. Exit code 0 (it reports, it does not gate).
//   AGORA_SMOKE_WEB_URL (default http://localhost:3000), AGORA_SMOKE_CHROMIUM (optional browser),
//   AGORA_CRAWL_OUT (default /tmp/agora-crawl), AGORA_CRAWL_WIDTHS (default 390,1280),
//   AGORA_CRAWL_MAX_PAGES (default 120), AGORA_CRAWL_MAX_CLICKS (per page and width, default 40)
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const OUT = process.env.AGORA_CRAWL_OUT || "/tmp/agora-crawl";
const WIDTHS = (process.env.AGORA_CRAWL_WIDTHS || "390,1280").split(",").map(Number);
const MAX_PAGES = Number(process.env.AGORA_CRAWL_MAX_PAGES || 120);
const MAX_CLICKS = Number(process.env.AGORA_CRAWL_MAX_CLICKS || 40);
const PER_PATTERN = 2; // dynamic routes: at most this many concrete pages per pattern (e.g. /questions/[id])
mkdirSync(OUT, { recursive: true });

// Static routes (find web/src/app -name page.tsx), plus seeds for dynamic ones from the mock fixtures.
const SEEDS = [
  "/", "/signin", "/terms", "/privacy", "/help", "/help/whats-new", "/rules", "/contact", "/status", "/licences",
  "/kit-preview", "/waitlist/confirm", "/waitlist/unsubscribe", "/invite", "/auth/callback",
  "/home", "/discover", "/requests", "/chats", "/profile", "/profile/edit", "/profile/avatar", "/notifications",
  "/settings", "/search", "/search?q=plankton", "/questions", "/questions/ask", "/questions/communities",
  "/questions/communities/new", "/questions/review", "/surveys", "/secure", "/reputation", "/tools", "/connect-ai",
  "/connect-ai/authorize", "/idea-market", "/escrow", "/business", "/groups/explore", "/onboarding", "/account-status",
  "/cold-read", "/moderation", "/support-queue", "/operations", "/waitlist-staff", "/escrow-staff", "/feature-queues", "/tickles", "/vault",
  "/profile/u_lin", "/questions/q_bloom", "/questions/communities/replication", "/chats/g_bayes",
  "/chats/g_bayes/manage", "/join/g_bayes", "/home/post/p_bloom1", "/escrow/deal_1", "/idea-market/idea_1", "/idea-market/matches/match_1", "/look-then-pay", "/look-then-pay/ltpl_1", "/look-then-pay/purchases/ltpp_1",
  "/tickles/tk_1", "/business/northwind-bio", "/signed-skills", "/signed-skills/sk_1", "/signed-skills/new",
];
// Never pressed: would pay, delete or close an account, send email or end the session in a real system.
const SKIP = /\b(delete|close|deactivate|erase|remove)\b.*\baccount\b|\bpay\b|\bpayment|purchase|\bbuy\b|checkout|\bfund\b|release (the )?(money|funds|escrow)|send (an? )?e-?mail|email (me|us|them)|unsubscribe|sign ?out|log ?out|wipe|delete everything|transfer/i;
const BROKEN = /Application error|Unhandled Runtime Error|Internal Server Error|Something went wrong/;

const pattern = (path) => path.split("?")[0]
  .replace(/\/(u|g|q|p|deal|idea|tk|st|c|n|m)_[A-Za-z0-9_]+/g, "/[$1_id]")
  .replace(/\/(help|business|desk|settings|surveys|questions\/communities)\/(?!new$|whats-new$)[a-z0-9-]+$/, "/$1/[slug]");
const safeName = (s) => s.replace(/^\//, "").replace(/[^A-Za-z0-9._-]+/g, "_").slice(0, 80) || "root";

const results = []; // one row per page and width
const skipped = new Map(); // label -> pages
const queue = [...SEEDS];
const seen = new Set();
const perPattern = new Map();

function enqueue(path) {
  if (seen.has(path) || queue.includes(path)) return;
  const pat = pattern(path);
  if (pat !== path.split("?")[0]) {
    const n = perPattern.get(pat) || 0;
    if (n >= PER_PATTERN) return;
    perPattern.set(pat, n + 1);
  }
  queue.push(path);
}

function watch(page, sink) {
  page.on("console", (m) => { if (m.type() === "error") sink.console.push(m.text().slice(0, 220)); });
  page.on("pageerror", (e) => sink.pageErrors.push(String(e.message || e).slice(0, 220)));
  page.on("response", (r) => {
    const u = r.url();
    if (r.status() >= 400 && u.startsWith(WEB)) sink.http.push(`${r.status()} ${u.replace(WEB, "")}`.slice(0, 200));
  });
  page.on("requestfailed", (r) => {
    const f = r.failure()?.errorText || "";
    if (!/ERR_ABORTED/.test(f)) sink.failed.push(`${f} ${r.url().replace(WEB, "")}`.slice(0, 200));
  });
}

async function open(page, path) {
  const res = await page.goto(`${WEB}${path}`, { waitUntil: "networkidle", timeout: 45000 });
  await page.waitForTimeout(300);
  return res ? res.status() : 0;
}

async function layout(page, width) {
  return page.evaluate((vw) => {
    const out = { overflowX: 0, offscreen: [], covered: [], clipped: [], underBar: 0 };
    const doc = document.scrollingElement || document.documentElement;
    out.overflowX = Math.max(0, doc.scrollWidth - doc.clientWidth);
    const label = (el) => (el.getAttribute("aria-label") || el.textContent || el.getAttribute("title") || el.tagName)
      .trim().replace(/\s+/g, " ").slice(0, 40);
    const inScroller = (el) => {
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const ox = getComputedStyle(p).overflowX;
        if (ox === "auto" || ox === "scroll" || ox === "hidden" || ox === "clip") return true;
      }
      return false;
    };
    const els = [...document.querySelectorAll("a[href], button, [role=button], [role=tab], input, select, textarea, summary")];
    for (const el of els) {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      if (r.width < 1 || r.height < 1 || cs.visibility === "hidden" || cs.display === "none" || Number(cs.opacity) === 0) continue;
      if (el.closest("[aria-hidden=true], .skip-link, .sr-only, .visually-hidden")) continue;
      // Inside a closed <details> (not its summary): not rendered, though it still reports a box.
      const shut = el.closest("details:not([open])");
      if (shut && el.tagName !== "SUMMARY" && !el.closest("summary")) continue;
      // Clipped away by an ancestor with overflow other than visible: invisible. Report focusable ones (a keyboard
      // user can land on them) separately instead of as "covered".
      const cx0 = r.left + r.width / 2, cy0 = r.top + r.height / 2;
      let clippedBy = null;
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const pcs = getComputedStyle(p);
        if (pcs.overflow === "visible") continue;
        // A scroll container (chips row, tab strip) reveals its items by scrolling: not a problem.
        if (/auto|scroll/.test(pcs.overflowX) || /auto|scroll/.test(pcs.overflowY)) break;
        const pr = p.getBoundingClientRect();
        if (cx0 < pr.left || cx0 > pr.right || cy0 < pr.top || cy0 > pr.bottom) { clippedBy = p; break; }
      }
      if (clippedBy) {
        if (el.tabIndex >= 0) out.clipped.push(`${el.tagName.toLowerCase()} "${label(el)}" clipped by ${clippedBy.tagName.toLowerCase()}.${String(clippedBy.className).split(" ")[0]}`);
        continue;
      }
      if ((r.right > vw + 1 || r.left < -1) && !inScroller(el)) out.offscreen.push(`${el.tagName.toLowerCase()} "${label(el)}" x=${Math.round(r.left)}..${Math.round(r.right)}`);
      if (r.top >= 0 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= vw) {
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const hit = document.elementFromPoint(cx, cy);
        if (hit && hit !== el && !el.contains(hit) && !hit.contains(el) && !(el.labels && [...el.labels].some((l) => l.contains(hit)))) {
          const hl = hit.closest("label");
          let fixedBar = false;
          for (let p = hit; p && p !== document.body; p = p.parentElement) {
            const pos = getComputedStyle(p).position;
            if (pos === "fixed" || pos === "sticky") { fixedBar = true; break; }
          }
          if (fixedBar) out.underBar += 1; // scrolled under a fixed/sticky bar: normal while scrolling
          else if (!(hl && (hl.control === el || hl.contains(el)))) {
            out.covered.push(`${el.tagName.toLowerCase()} "${label(el)}" under ${hit.tagName.toLowerCase()}.${String(hit.className).split(" ")[0]}`);
          }
        }
      }
    }
    out.offscreen = out.offscreen.slice(0, 8);
    out.covered = out.covered.slice(0, 8);
    out.clipped = out.clipped.slice(0, 8);
    return out;
  }, width);
}

async function clickables(page) {
  return page.evaluate(() => {
    const items = [];
    const els = [...document.querySelectorAll("button, [role=button], [role=tab], [role=switch], [role=menuitem], summary")];
    els.forEach((el, i) => {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      if (r.width < 1 || r.height < 1 || cs.visibility === "hidden" || cs.display === "none") return;
      if (el.disabled || el.getAttribute("aria-disabled") === "true") return;
      const text = (el.getAttribute("aria-label") || el.textContent || el.getAttribute("title") || "").trim().replace(/\s+/g, " ");
      items.push({ i, text: text.slice(0, 60) });
    });
    return items;
  });
}

async function links(page) {
  return page.evaluate((origin) => [...document.querySelectorAll("a[href]")]
    .map((a) => a.href).filter((h) => h.startsWith(origin)).map((h) => h.slice(origin.length).split("#")[0])
    .filter((h) => h && !h.startsWith("/_next") && !/\.(png|jpg|svg|pdf|zip|json|txt)$/.test(h)), WEB);
}

async function crawlPage(browser, path, width) {
  const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 800 }, isMobile: width < 600,
    hasTouch: width < 600 });
  const page = await ctx.newPage();
  const sink = { console: [], pageErrors: [], http: [], failed: [] };
  watch(page, sink);
  const row = { path, width, status: 0, notFound: false, errorText: "", layout: null, clicks: 0, clickProblems: [],
    navigations: [], shots: [] };
  try {
    row.status = await open(page, path);
    const text = await page.locator("body").innerText({ timeout: 10000 }).catch(() => "");
    row.notFound = /Page not found/.test(text);
    if (BROKEN.test(text)) row.errorText = text.match(BROKEN)[0];
    row.layout = await layout(page, width);
    const lay = row.layout;
    if (lay.overflowX > 2 || lay.offscreen.length || lay.covered.length || lay.clipped.length || row.errorText) {
      const f = `${safeName(path)}-${width}-layout.png`;
      await page.screenshot({ path: `${OUT}/${f}`, fullPage: false });
      row.shots.push(f);
    }
    for (const l of await links(page)) enqueue(l);

    const startUrl = page.url();
    let items = await clickables(page);
    let done = 0;
    const tried = new Set();
    for (let k = 0; k < items.length && done < MAX_CLICKS; k += 1) {
      const it = items[k];
      const key = `${it.text}#${it.i}`;
      if (tried.has(key)) continue;
      tried.add(key);
      if (SKIP.test(it.text)) {
        const s = skipped.get(it.text) || new Set();
        s.add(path);
        skipped.set(it.text, s);
        continue;
      }
      const before = { pe: sink.pageErrors.length, ce: sink.console.length };
      try {
        const loc = page.locator("button, [role=button], [role=tab], [role=switch], [role=menuitem], summary").nth(it.i);
        await loc.click({ timeout: 3000, trial: false });
        done += 1;
        await page.waitForTimeout(350);
      } catch (e) {
        const msg = String(e.message || e).split("\n")[0];
        if (!/Timeout|not attached|detached|outside of the viewport|intercepts pointer/.test(msg)) {
          row.clickProblems.push(`"${it.text}": ${msg.slice(0, 120)}`);
        } else if (/intercepts pointer/.test(msg)) {
          row.clickProblems.push(`"${it.text}": covered by another element (cannot be clicked)`);
        }
        continue;
      }
      const t = await page.locator("body").innerText({ timeout: 5000 }).catch(() => "");
      const newPe = sink.pageErrors.slice(before.pe);
      if (BROKEN.test(t) || newPe.length) {
        row.clickProblems.push(`"${it.text}": ${newPe[0] || t.match(BROKEN)?.[0]}`);
        const f = `${safeName(path)}-${width}-click-${safeName(it.text).slice(0, 30)}.png`;
        await page.screenshot({ path: `${OUT}/${f}` }).catch(() => {});
        row.shots.push(f);
      }
      if (page.url() !== startUrl) {
        const to = page.url().replace(WEB, "");
        row.navigations.push(`"${it.text}" -> ${to}`);
        enqueue(to.split("#")[0]);
        await open(page, path);
        items = await clickables(page);
        continue;
      }
      // Close any dialog or menu the click opened, then refresh the list (a click may add or remove buttons).
      if (await page.locator("[role=dialog]:visible, dialog[open]").count()) {
        await page.keyboard.press("Escape");
        await page.waitForTimeout(200);
        if (await page.locator("[role=dialog]:visible, dialog[open]").count()) {
          await open(page, path);
        }
      }
      const fresh = await clickables(page);
      if (fresh.length !== items.length) items = fresh;
    }
    row.clicks = done;
  } catch (e) {
    row.clickProblems.push(`page: ${String(e.message || e).split("\n")[0].slice(0, 160)}`);
  }
  Object.assign(row, sink);
  // Mock mode has no API: count only problems, not the expected quiet.
  await ctx.close();
  return row;
}

const executablePath = process.env.AGORA_SMOKE_CHROMIUM || undefined;
const browser = await chromium.launch({ executablePath, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
const t0 = Date.now();
while (queue.length && seen.size < MAX_PAGES) {
  const path = queue.shift();
  if (seen.has(path)) continue;
  seen.add(path);
  for (const width of WIDTHS) {
    const row = await crawlPage(browser, path, width);
    results.push(row);
    const flags = [row.status >= 400 ? `HTTP ${row.status}` : "", row.notFound ? "NOT FOUND" : "", row.errorText,
      row.pageErrors.length ? `${row.pageErrors.length} page errors` : "", row.console.length ? `${row.console.length} console errors` : "",
      row.http.length ? `${row.http.length} 4xx/5xx` : "", row.layout?.overflowX > 2 ? `overflow-x ${row.layout.overflowX}px` : "",
      row.layout?.offscreen.length ? `${row.layout.offscreen.length} off-screen` : "", row.layout?.covered.length ? `${row.layout.covered.length} covered` : "",
      row.layout?.clipped.length ? `${row.layout.clipped.length} focusable but clipped` : "",
      row.clickProblems.length ? `${row.clickProblems.length} click problems` : ""].filter(Boolean);
    console.log(`${flags.length ? "PROBLEM" : "ok     "} ${width} ${path} clicks=${row.clicks}${flags.length ? " | " + flags.join(", ") : ""}`);
  }
}
await browser.close();
const summary = { web: WEB, widths: WIDTHS, pages: seen.size, rows: results.length, seconds: Math.round((Date.now() - t0) / 1000),
  clicks: results.reduce((a, r) => a + r.clicks, 0), notVisited: queue,
  skipped: Object.fromEntries([...skipped].map(([k, v]) => [k, [...v]])) };
writeFileSync(`${OUT}/crawl.json`, JSON.stringify({ summary, results }, null, 1));
console.log(`\n${summary.pages} pages x ${WIDTHS.length} widths, ${summary.clicks} clicks in ${summary.seconds}s; skipped labels: ${Object.keys(summary.skipped).join(" | ") || "none"}`);
