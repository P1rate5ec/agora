// Responsive and accessibility gates in MOCK mode (NEXT_PUBLIC_API_MOCK=1), Kimi M7 and redesign §9. For every
// launch-core route at 320, 360, 390, 768, 860, 1024, 1280 and 1440 px wide:
//   N6  no horizontal scroll, and no visible element wider than the viewport (unless a scrolling/clipping box holds it);
//   A7  no text clipped in the primary nav (bottom nav on phones, sidebar on desktop) with text at 150%;
//   T1-T4  on widths <= 860, every button, link and form control in the main content is at least 44 px tall, and
//       icon-only controls at least 44x44 (text links laid out inline are exempt, as WCAG 2.5.8's inline rule allows);
//   F1  tabbing through the first 30 focusable elements, each shows a focus indicator (outline or ring);
//   R1  with reduced motion, no CSS animation or transition longer than 0.01 s is running.
// Then axe-core (devDependency, injected from node_modules into the page; nothing ships to members) on every route in
// the dark (Dusk), light and sumi themes: WCAG 2.x A/AA rules plus landmark and heading-order best practices.
// Usage: AGORA_SMOKE_WEB_URL=http://localhost:3100 node e2e/viewports.mock.mjs   (exit code = number of failures)
//   AGORA_SMOKE_CHROMIUM (optional browser), AGORA_VIEWPORT_ROUTES (comma list, optional), AGORA_VIEWPORT_QUICK=1
//   (only 320, 390 and 1280; for local iteration).
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { STAFF_GATES, STAFF_ROUTES, staffOn } from "./staff-mock.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const HERE = path.dirname(fileURLToPath(import.meta.url));
const AXE = readFileSync(path.join(HERE, "..", "node_modules", "axe-core", "axe.min.js"), "utf8");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const ROUTES = (process.env.AGORA_VIEWPORT_ROUTES || [
  "/home", "/discover", "/requests", "/questions", "/questions/q_bloom", "/chats", "/notifications", "/profile", "/profile/edit",
  "/profile/u_lin", "/settings", "/search?q=plankton", "/tools", "/groups/explore",
  ...STAFF_GATES,
].join(",")).split(",");
const WIDTHS = process.env.AGORA_VIEWPORT_QUICK ? [320, 390, 1280] : [320, 360, 390, 768, 860, 1024, 1280, 1440];
const THEMES = ["dark", "light", "sumi"];
const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const AXE_EXTRA = ["heading-order", "landmark-one-main", "landmark-unique", "landmark-no-duplicate-banner",
  "landmark-no-duplicate-contentinfo", "region", "page-has-heading-one", "empty-heading"];

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
const report = (tag, problems) => {
  if (problems.length) { failed += 1; console.log(`FAIL ${tag}:\n  - ${problems.slice(0, 12).join("\n  - ")}${problems.length > 12 ? `\n  - … ${problems.length - 12} more` : ""}`); }
  else console.log(`PASS ${tag}`);
};

async function open(page, route) {
  if (STAFF_ROUTES.includes(route)) await staffOn(page);
  await page.goto(`${WEB}${route}`, { waitUntil: "networkidle", timeout: 60000 });
  await page.addStyleTag({ content: "nextjs-portal{display:none!important}" }); // the dev-only Next.js badge
  await page.waitForTimeout(250);
}

// ---------------------------------------------------------------- layout, nav text, targets (in the page)
const LAYOUT = (touch) => {
  const vw = window.innerWidth;
  const shown = (el) => {
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none" || Number(cs.opacity) === 0) return false;
    if (el.closest(".sr-only, [aria-hidden='true'], [inert], [hidden]")) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  };
  const desc = (el) => {
    const id = el.id ? `#${el.id}` : "";
    const cls = typeof el.className === "string" && el.className.trim() ? `.${el.className.trim().split(/\s+/).slice(0, 2).join(".")}` : "";
    const text = (el.getAttribute("aria-label") || el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 28);
    return `${el.tagName.toLowerCase()}${id}${cls}${text ? ` "${text}"` : ""}`;
  };
  // A box that scrolls or clips sideways holds its children: they may be wider than the screen.
  const heldSideways = (el) => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === "auto" || ox === "scroll" || ox === "hidden" || ox === "clip") return true;
    }
    return false;
  };
  const out = { scrollW: document.documentElement.scrollWidth, wide: [], small: [], navClip: [] };
  for (const el of document.body.querySelectorAll("*")) {
    if (out.wide.length >= 8) break;
    if (getComputedStyle(el).position === "fixed" && el.closest("[aria-hidden='true'], [inert]")) continue;
    const r = el.getBoundingClientRect();
    // Fully off-screen (a skip link parked at -9999px until focused) causes no scroll; only a partial overflow counts.
    if (r.right <= 0 || r.left >= vw) continue;
    if ((r.right > vw + 1 || r.left < -1) && shown(el) && !heldSideways(el)) out.wide.push(`${desc(el)} ${Math.round(r.left)}..${Math.round(r.right)}`);
  }
  if (touch) {
    const main = document.querySelector("main, #main, .main") || document.body;
    for (const el of main.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=switch], [role=radio]")) {
      if (!shown(el) || el.disabled) continue;
      if (el.matches("input[type=checkbox], input[type=radio]") && el.closest("label")) continue; // the label is the target
      if (el.matches("input[type=file]")) continue; // visually replaced by its label
      const cs = getComputedStyle(el);
      // Text links (inline, or a bare name/title link with no box of its own: no padding, border or fill) are exempt,
      // as WCAG 2.5.8's inline exception allows; chips, buttons and boxed links are not.
      const bare = !parseFloat(cs.paddingTop) && !parseFloat(cs.borderTopWidth) && /rgba\(0, 0, 0, 0\)|transparent/.test(cs.backgroundColor)
        && [...el.children].every((c) => getComputedStyle(c).display.startsWith("inline") || c.matches(".sr-only"));
      if (el.tagName === "A" && (cs.display === "inline" || bare)) continue;
      const r = el.getBoundingClientRect();
      const iconOnly = !(el.textContent || "").replace(/[\s×⋯…↻▾✓+−-]/g, "").trim() || el.classList.contains("kit-icon-btn");
      if (r.height < 43.5 || (iconOnly && r.width < 43.5)) out.small.push(`${desc(el)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
  }
  return out;
};

const NAV_TEXT = () => {
  // A7: scale every nav text node's font by 1.5 (what a 150% text-size setting does), then look for clipping.
  const nav = [...document.querySelectorAll(".bottom-nav, .sidebar nav, nav.nav, .side-nav, aside nav")]
    .filter((n) => n.getBoundingClientRect().width > 0);
  const out = [];
  for (const n of nav) {
    for (const el of n.querySelectorAll("*")) {
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs) el.style.fontSize = `${fs * 1.5}px`;
    }
  }
  for (const n of nav) {
    for (const el of n.querySelectorAll("a, a *")) {
      if (!el.textContent.trim() || el.closest(".sr-only, [aria-hidden='true']")) continue;
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden") continue;
      const clips = cs.overflow !== "visible" || cs.textOverflow === "ellipsis";
      if (clips && (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1)) {
        out.push(`"${el.textContent.trim().slice(0, 20)}" ${el.scrollWidth}x${el.scrollHeight} in ${el.clientWidth}x${el.clientHeight}`);
      }
      const link = el.closest("a");
      if (el !== link && link) {
        const a = link.getBoundingClientRect(), b = el.getBoundingClientRect();
        if (b.width > 0 && (b.right > a.right + 1 || b.left < a.left - 1) && getComputedStyle(link).overflow !== "visible") {
          out.push(`"${el.textContent.trim().slice(0, 20)}" spills out of its link`);
        }
      }
    }
  }
  return [...new Set(out)];
};

// ---------------------------------------------------------------- 1. layout, targets, nav text at every width
for (const width of WIDTHS) {
  const touch = width <= 860;
  const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: 860 }, isMobile: touch, hasTouch: touch, deviceScaleFactor: 1 });
  for (const route of ROUTES) {
    const page = await context.newPage();
    const problems = [];
    try {
      await open(page, route);
      const m = await page.evaluate(LAYOUT, touch);
      if (m.scrollW > width) problems.push(`N6 horizontal scroll ${m.scrollW} > ${width}`);
      for (const w of m.wide) problems.push(`N6 wider than the viewport: ${w}`);
      for (const s of m.small) problems.push(`T target under 44px: ${s}`);
      for (const c of await page.evaluate(NAV_TEXT)) problems.push(`A7 nav text clipped at 150%: ${c}`);
    } catch (e) {
      problems.push(String(e.message || e).split("\n")[0]);
    }
    report(`${width} ${route}`, problems);
    await page.close();
  }
  await context.close();
}

// ---------------------------------------------------------------- 1b. Discover on phones: the best match is reachable
// D1: at 360x740, 390x844 and 430x932 the first suggestion card, its "Why you match" line and its Skip / Connect
//     buttons sit fully inside the viewport and above the bottom nav, with no scrolling (the weekly intro comes after it);
// D2: the cards keep the API's order at every width (the phone list equals the desktop grid);
// D3: skipping the top card does not move what is below the stack (no layout shift), and Undo brings the card back;
// D4: Saved for later is one tap from the top of the screen.
{
  const orderAt = async (width, height) => {
    const context = await browser.newContext({ bypassCSP: true, viewport: { width, height }, isMobile: width <= 860, hasTouch: width <= 860, deviceScaleFactor: 1 });
    const page = await context.newPage();
    await open(page, "/discover?mockState=off");
    const list = page.getByRole("button", { name: "Show as list" });
    if (await list.isVisible().catch(() => false)) await list.click();
    const names = await page.locator(".dc-card .dc-name").allTextContents();
    await context.close();
    return names;
  };
  const desktop = await orderAt(1280, 900);
  for (const [width, height] of [[360, 740], [390, 844], [430, 932]]) {
    const problems = [];
    const context = await browser.newContext({ bypassCSP: true, viewport: { width, height }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 });
    const page = await context.newPage();
    try {
      await open(page, "/discover?mockState=off");
      await page.locator(".dc-card").first().waitFor();
      const m = await page.evaluate(() => {
        const card = document.querySelector(".dc-card:not(.is-behind)");
        const nav = document.querySelector(".bottom-nav");
        const limit = Math.min(window.innerHeight, nav && nav.getBoundingClientRect().height ? nav.getBoundingClientRect().top : Infinity);
        const box = (sel) => { const el = card?.querySelector(sel); return el ? el.getBoundingClientRect() : null; };
        const parts = { card: card?.getBoundingClientRect(), why: box(".dc-why"), skip: box(".dc-acts .dc-act"), connect: box(".dc-connect-btn") };
        return { scrollY: window.scrollY, limit, parts: Object.fromEntries(Object.entries(parts).map(([k, r]) => [k, r ? { top: r.top, bottom: r.bottom } : null])) };
      });
      if (m.scrollY > 0) problems.push(`D1 page scrolled on load (${m.scrollY})`);
      for (const [k, r] of Object.entries(m.parts)) {
        if (!r) problems.push(`D1 first card has no ${k}`);
        else if (r.top < 0 || r.bottom > m.limit + 0.5) problems.push(`D1 first card ${k} ${Math.round(r.top)}..${Math.round(r.bottom)} not within 0..${Math.round(m.limit)}`);
      }
      const saved = page.getByRole("button", { name: /^Saved for later/ });
      const sb = await saved.boundingBox();
      if (!sb || sb.y + sb.height > m.limit) problems.push("D4 no Saved for later button above the fold");
      const phone = await orderAt(width, height);
      if (JSON.stringify(phone) !== JSON.stringify(desktop)) problems.push(`D2 order ${phone.join(", ")} differs from desktop ${desktop.join(", ")}`);
      // D3: skip the top card; what follows the stack must not move.
      const below = page.locator(".dc-left");
      const y0 = (await below.boundingBox())?.y;
      const first = (await page.locator(".dc-card:not(.is-behind) .dc-name").textContent())?.trim();
      await page.locator(".dc-card:not(.is-behind)").getByRole("button", { name: "Skip" }).click();
      await page.getByText(`Skipped ${first}.`).first().waitFor();
      await page.waitForTimeout(400);
      const y1 = (await below.boundingBox())?.y;
      if (y0 === undefined || y1 === undefined) problems.push("D3 no line under the stack");
      else if (Math.abs(y1 - y0) > 1) problems.push(`D3 content under the stack moved ${Math.round(y1 - y0)}px after Skip`);
      await page.getByRole("button", { name: "Undo" }).click();
      await page.waitForTimeout(400);
      const back = (await page.locator(".dc-card:not(.is-behind) .dc-name").textContent())?.trim();
      if (back !== first) problems.push(`D3 Undo did not bring ${first} back to the top (top is ${back})`);
      await saved.click();
      await page.waitForTimeout(700);
      const focused = await page.evaluate(() => document.activeElement?.id);
      if (focused !== "saved-h") problems.push(`D4 Saved for later did not move to the saved list (focus on ${focused})`);
    } catch (e) {
      problems.push(String(e.message || e).split("\n")[0]);
    }
    report(`discover ${width}x${height}`, problems);
    await context.close();
  }
}

// ---------------------------------------------------------------- 2. focus visible and reduced motion
for (const width of [390, 1280]) {
  const touch = width <= 860;
  const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: 860 }, isMobile: false, hasTouch: false, reducedMotion: "reduce" });
  for (const route of ROUTES) {
    const page = await context.newPage();
    const problems = [];
    try {
      await open(page, route);
      // R1: nothing longer than 0.01 s animates under reduced motion.
      const running = await page.evaluate(() => document.getAnimations()
        .filter((a) => a.playState === "running")
        .map((a) => ({ d: Number(a.effect?.getComputedTiming().duration) || 0, it: a.effect?.getComputedTiming().iterations, name: a.animationName || a.transitionProperty || a.constructor.name,
          el: a.effect?.target ? `${a.effect.target.tagName.toLowerCase()}.${String(a.effect.target.className).split(" ")[0]}` : "?" }))
        .filter((a) => a.d > 10 || a.it === Infinity));
      for (const a of running) problems.push(`R1 animation under reduced motion: ${a.name} ${a.d}ms on ${a.el}`);
      // F1: the first 30 Tab stops each show a focus indicator.
      await page.evaluate(() => { document.activeElement?.blur?.(); window.scrollTo(0, 0); });
      const seen = new Set();
      for (let i = 0; i < 30; i += 1) {
        await page.keyboard.press("Tab");
        const f = await page.evaluate(async () => {
          // Under reduced motion every property still transitions for 0.01 ms (globals.css; transition-property
          // defaults to all), so read the style after two frames: right after the key press a loaded machine still
          // computes the transition's start (outline 0px), which reported focus rings that are there as missing.
          await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
          const el = document.activeElement;
          if (!el || el === document.body) return null;
          const cs = getComputedStyle(el);
          const outline = cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0;
          const ring = cs.boxShadow && cs.boxShadow !== "none";
          // A field inside a composer may show focus on its box instead (":focus-within" ring, up to 3 levels up).
          let box = false;
          for (let p = el.parentElement, i = 0; p && i < 3 && !box; p = p.parentElement, i += 1) {
            const ps = getComputedStyle(p);
            box = p.matches(":focus-within") && ((ps.outlineStyle !== "none" && parseFloat(ps.outlineWidth) > 0) || (ps.boxShadow && ps.boxShadow !== "none"));
          }
          const label = (el.getAttribute("aria-label") || el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 28);
          return { ok: outline || ring || box, key: `${el.tagName.toLowerCase()} "${label}"`, visible: el.getBoundingClientRect().width > 0 };
        });
        if (!f) break;
        if (seen.has(f.key)) continue;
        seen.add(f.key);
        if (f.visible && !f.ok) problems.push(`F1 no visible focus on ${f.key}`);
      }
      void touch;
    } catch (e) {
      problems.push(String(e.message || e).split("\n")[0]);
    }
    report(`focus+motion ${width} ${route}`, problems);
    await page.close();
  }
  await context.close();
}

// ---------------------------------------------------------------- 3. axe-core in three themes
for (const theme of THEMES) {
  for (const width of theme === "dark" ? [390, 1280] : [1280]) {
    const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: 900 }, reducedMotion: "reduce" });
    await context.addInitScript((t) => { try { window.localStorage.setItem("agora.theme", t); } catch { /* storage off */ } }, theme);
    for (const route of ROUTES) {
      const page = await context.newPage();
      const problems = [];
      try {
        await open(page, route);
        await page.addScriptTag({ content: AXE });
        const res = await page.evaluate(async ({ tags, extra }) => {
          const r = await window.axe.run(document, {
            runOnly: { type: "tag", values: tags }, rules: Object.fromEntries(extra.map((id) => [id, { enabled: true }])),
            resultTypes: ["violations"],
          });
          const more = await window.axe.run(document, { runOnly: { type: "rule", values: extra }, resultTypes: ["violations"] });
          return [...r.violations, ...more.violations].map((v) => ({
            id: v.id, impact: v.impact, n: v.nodes.length,
            where: v.nodes.slice(0, 3).map((x) => `${x.target.join(" ")}${x.any?.[0]?.message ? ` (${x.any[0].message.slice(0, 90)})` : ""}`),
          }));
        }, { tags: AXE_TAGS, extra: AXE_EXTRA });
        const byId = new Map();
        for (const v of res) if (!byId.has(v.id)) byId.set(v.id, v);
        for (const v of byId.values()) problems.push(`axe ${v.id} (${v.impact}, ${v.n}): ${v.where.join(" | ")}`);
      } catch (e) {
        problems.push(String(e.message || e).split("\n")[0]);
      }
      report(`axe ${theme} ${width} ${route}`, problems);
      await page.close();
    }
    await context.close();
  }
}

await browser.close();
console.log(failed ? `${failed} failed` : "all viewport and accessibility checks passed");
process.exit(failed);
