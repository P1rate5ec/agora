// Design-consistency gate in MOCK mode (NEXT_PUBLIC_API_MOCK=1), design review phase A. For every launch-core route at
// 390 and 1280 px wide it fails on:
//   C1  a native <select> or <input type=time> (use the kit Select / TimeField);
//   C2  member-visible text that looks like an internal value: an ISO date (2025-12-05), an ISO week (2025-W49),
//       an enum key (FOO.BAR, foo.bar), "humans_only" or the word "mock" (the MOCK DATA tag in the shell is allowed;
//       "e.g.", "i.e." and dotted words inside an e-mail address or URL are not counted);
//   C3  on phones, primary Tabs (Tabs sticky, [data-primary]) whose top is not directly under the top bar (24 px);
//   C4  an <img> avatar next to an initials tile for the same person (one Avatar per person);
//   C5  at 1280, main content starting below y = 180.
// Each failure names the route, the selector and the text.
// Usage: AGORA_SMOKE_WEB_URL=http://localhost:3100 node e2e/consistency.mock.mjs   (exit code = number of failing routes)
//   AGORA_SMOKE_CHROMIUM (optional browser), AGORA_VIEWPORT_ROUTES (comma list, optional; same list as viewports).
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const ROUTES = (process.env.AGORA_VIEWPORT_ROUTES || [
  "/home", "/discover", "/requests", "/questions", "/questions/q_bloom", "/chats", "/notifications", "/profile",
  "/profile/u_lin", "/settings", "/search?q=plankton", "/tools", "/groups/explore",
].join(",")).split(",");

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
const report = (tag, problems) => {
  if (problems.length) { failed += 1; console.log(`FAIL ${tag}:\n  - ${problems.slice(0, 12).join("\n  - ")}${problems.length > 12 ? `\n  - … ${problems.length - 12} more` : ""}`); }
  else console.log(`PASS ${tag}`);
};

async function open(page, route) {
  await page.goto(`${WEB}${route}`, { waitUntil: "networkidle", timeout: 60000 });
  await page.addStyleTag({ content: "nextjs-portal{display:none!important}" }); // the dev-only Next.js badge
  await page.waitForTimeout(400);
}

const CHECK = ({ phone, desktop }) => {
  const out = [];
  const shown = (el) => {
    if (!el.isConnected) return false;
    if (el.closest("[hidden], [aria-hidden='true'], [inert], script, style, noscript, template")) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none" || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return (r.width > 1 && r.height > 1) || el.closest(".sr-only") !== null;
  };
  const desc = (el) => {
    const id = el.id ? `#${el.id}` : "";
    const cls = typeof el.className === "string" && el.className.trim() ? `.${el.className.trim().split(/\s+/).slice(0, 2).join(".")}` : "";
    const parent = el.parentElement;
    const pcls = parent && typeof parent.className === "string" && parent.className.trim() ? `${parent.tagName.toLowerCase()}.${parent.className.trim().split(/\s+/)[0]} > ` : "";
    return `${pcls}${el.tagName.toLowerCase()}${id}${cls}`;
  };

  // C1 native pickers
  for (const el of document.querySelectorAll("select, input[type=time]")) {
    out.push(`C1 native ${el.tagName === "SELECT" ? "<select>" : "<input type=time>"}: ${desc(el)}${el.getAttribute("aria-label") ? ` "${el.getAttribute("aria-label")}"` : ""}${el.name ? ` name=${el.name}` : ""}`);
  }

  // C2 internal-looking text
  const BAD = /\b\d{4}-\d{2}-\d{2}\b|\b\d{4}-W\d{2}\b|\b[A-Z_]+\.[A-Z_]+\b|humans_only|\bmock\b/gi;
  // First offending token, or null. Not counted: "e.g."/"i.e.", and dotted words inside an e-mail address or URL.
  const bad = (text) => {
    for (const m of text.matchAll(BAD)) {
      if (/^(e\.g|i\.e)$/i.test(m[0])) continue;
      const start = text.lastIndexOf(" ", m.index) + 1;
      const end = text.indexOf(" ", m.index + m[0].length);
      const word = text.slice(start, end < 0 ? undefined : end);
      if (/\./.test(m[0]) && /@|:\/\/|^www\./.test(word)) continue;
      return m[0];
    }
    return null;
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const text = (n.nodeValue || "").replace(/\s+/g, " ").trim();
    if (!text) continue;
    const hit = bad(text);
    if (!hit) continue;
    const el = n.parentElement;
    if (!el || !shown(el) || el.closest(".tag-mock, code, pre, textarea, input")) continue;
    if (/^[A-Z]\.[A-Z]$/.test(hit)) continue; // an abbreviation such as "U.S"
    const key = `${desc(el)}|${hit}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(`C2 internal text "${hit}" in ${desc(el)}: "${text.slice(0, 80)}"`);
  }
  for (const el of document.querySelectorAll("[aria-label], [title], [placeholder], img[alt]")) {
    for (const attr of ["aria-label", "title", "placeholder", "alt"]) {
      const v = el.getAttribute(attr);
      if (!v || el.closest(".tag-mock")) continue;
      const hit = bad(v);
      if (hit && shown(el)) out.push(`C2 internal text "${hit}" in ${desc(el)}[${attr}]: "${v.slice(0, 80)}"`);
    }
  }

  // C3 primary tabs under the top bar on phones
  if (phone) {
    const bar = document.querySelector(".mobile-bar");
    const barBottom = bar && shown(bar) ? bar.getBoundingClientRect().bottom : 0;
    for (const tabs of document.querySelectorAll("[data-primary] [role=tablist], [role=tablist][data-primary]")) {
      if (!shown(tabs)) continue;
      const top = tabs.getBoundingClientRect().top + window.scrollY;
      if (Math.abs(top - barBottom) > 24) {
        const label = tabs.getAttribute("aria-label") || (tabs.textContent || "").replace(/\s+/g, " ").trim().slice(0, 40);
        out.push(`C3 primary tabs ${desc(tabs)} "${label}" start at y=${Math.round(top)}, top bar ends at ${Math.round(barBottom)}`);
      }
    }
  }

  // C4 a photo avatar next to an initials tile
  const INITIALS = /^[A-ZÀ-ɏ]{1,3}$/;
  const tile = (el) => {
    const r = el.getBoundingClientRect();
    return r.width >= 16 && r.width <= 120 && Math.abs(r.width - r.height) <= 4;
  };
  for (const img of document.querySelectorAll("img")) {
    if (!shown(img) || !tile(img)) continue;
    // Look one row up: the avatar's wrapper and its siblings.
    let row = img.parentElement;
    for (let i = 0; i < 2 && row && row.parentElement && row.childElementCount < 2; i += 1) row = row.parentElement;
    if (!row) continue;
    const scope = row.parentElement || row;
    for (const el of scope.querySelectorAll("span, div")) {
      if (el.contains(img) || img.contains(el) || el.childElementCount || !shown(el) || !tile(el)) continue;
      const t = (el.textContent || "").trim();
      if (!INITIALS.test(t)) continue;
      out.push(`C4 photo avatar ${desc(img)}${img.alt ? ` "${img.alt}"` : ""} next to initials tile ${desc(el)} "${t}"`);
      break;
    }
  }

  // C5 main content starts high enough on desktop
  if (desktop) {
    const main = document.querySelector("#content") || document.querySelector("main");
    if (main) {
      let first = null;
      const w = document.createTreeWalker(main, NodeFilter.SHOW_ELEMENT);
      for (let el = w.nextNode(); el; el = w.nextNode()) {
        if (!shown(el) || el.closest(".sr-only")) continue;
        const own = [...el.childNodes].some((c) => c.nodeType === 3 && c.nodeValue.trim());
        if (own || el.matches("img, input, textarea, button, svg, [role=combobox], .kit-sk, [class*='skeleton']")) { first = el; break; }
      }
      if (first) {
        const top = first.getBoundingClientRect().top + window.scrollY;
        if (top > 180) out.push(`C5 content starts at y=${Math.round(top)} (> 180): ${desc(first)} "${(first.textContent || "").trim().slice(0, 40)}"`);
      }
    }
  }
  return out;
};

for (const width of [390, 1280]) {
  const phone = width <= 680;
  const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: 860 }, isMobile: phone, hasTouch: phone, deviceScaleFactor: 1 });
  for (const route of ROUTES) {
    const page = await context.newPage();
    let problems = [];
    try {
      await open(page, route);
      problems = await page.evaluate(CHECK, { phone, desktop: width >= 1280 });
    } catch (e) {
      problems.push(String(e.message || e).split("\n")[0]);
    }
    report(`consistency ${width} ${route}`, problems);
    await page.close();
  }
  await context.close();
}

await browser.close();
console.log(failed ? `${failed} failed` : "all consistency checks passed");
process.exit(failed);
