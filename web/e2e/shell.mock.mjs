// Phone shell checks in MOCK mode (NEXT_PUBLIC_API_MOCK=1), redesign acceptance criteria (agora-ui-redesign-v1 §9):
//   N6  no horizontal scroll at 320 and 390 px wide;
//   N7  the first visible content element starts within the top 80 px (390x844);
//   M4  nothing ends up behind the bottom nav: scrolled to the end, the last content sits above it;
//   T2  the six bottom-nav items are each at least 44x44 and fully on screen.
// Usage: AGORA_SMOKE_WEB_URL=http://localhost:3100 node e2e/shell.mock.mjs   (exit code = number of failures)
//   AGORA_SMOKE_CHROMIUM (optional: an installed Chrome/Chromium instead of Playwright's own download)
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const ROUTES = ["/home", "/discover", "/requests", "/questions", "/chats", "/notifications", "/profile", "/settings", "/search", "/tools"];
const SIZES = [{ width: 320, height: 640 }, { width: 390, height: 844 }];

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
for (const viewport of SIZES) {
  const context = await browser.newContext({ bypassCSP: true, viewport, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  for (const route of ROUTES) {
    const page = await context.newPage();
    const problems = [];
    try {
      await page.goto(`${WEB}${route}`, { waitUntil: "networkidle", timeout: 60000 });
      await page.addStyleTag({ content: "nextjs-portal{display:none!important}" }); // the dev-only Next.js badge
      await page.waitForTimeout(300);
      const m = await page.evaluate(() => {
        const visible = (el) => {
          const r = el.getBoundingClientRect();
          if (r.width < 2 || r.height < 2) return false;
          const cs = getComputedStyle(el);
          return cs.visibility !== "hidden" && cs.display !== "none" && Number(cs.opacity) > 0 && cs.clipPath !== "inset(50%)";
        };
        // Content = something the member sees: a control, an image, text, or a drawn box (a card's border or fill).
        const isLeaf = (el) => {
          if (["INPUT", "BUTTON", "IMG", "SVG", "TEXTAREA", "SELECT", "A"].includes(el.tagName.toUpperCase())) return true;
          if ([...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) return true;
          const cs = getComputedStyle(el);
          return parseFloat(cs.borderTopWidth) > 0 || !/rgba\(0, 0, 0, 0\)|transparent/.test(cs.backgroundColor);
        };
        const content = document.querySelector(".content");
        let first = null;
        for (const el of content ? content.querySelectorAll("*") : []) {
          if (isLeaf(el) && visible(el) && !el.closest(".sr-only")) { first = el; break; }
        }
        const nav = document.querySelector(".bottom-nav");
        const links = nav ? [...nav.querySelectorAll("a")].map((a) => a.getBoundingClientRect()) : [];
        return {
          scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth,
          firstTop: first ? Math.round(first.getBoundingClientRect().top) : null,
          firstDesc: first ? `${first.tagName.toLowerCase()} "${(first.textContent || "").trim().slice(0, 30)}"` : "none",
          links: links.map((r) => ({ w: Math.round(r.width), h: Math.round(r.height), l: r.left, r: r.right })),
        };
      });
      if (m.scrollW > m.innerW) problems.push(`N6 horizontal scroll ${m.scrollW} > ${m.innerW}`);
      if (viewport.width === 390 && (m.firstTop === null || m.firstTop > 80)) problems.push(`N7 first content at ${m.firstTop}px (${m.firstDesc})`);
      if (m.links.length !== 6) problems.push(`bottom nav has ${m.links.length} items`);
      for (const l of m.links) if (l.w < 44 || l.h < 44 || l.l < 0 || l.r > viewport.width + 0.5) problems.push(`T2 nav item ${l.w}x${l.h}`);
      // M4: scroll to the end; the last piece of page content must end above the bottom nav.
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      await page.waitForTimeout(150);
      const m4 = await page.evaluate(() => {
        const nav = document.querySelector(".bottom-nav")?.getBoundingClientRect();
        const main = document.querySelector(".main");
        const kids = main ? [...main.children].filter((k) => k.getBoundingClientRect().height > 0) : [];
        const last = kids[kids.length - 1];
        return nav && last ? { lastBottom: Math.round(last.getBoundingClientRect().bottom), navTop: Math.round(nav.top) } : null;
      });
      if (!m4) problems.push("M4 could not find main / bottom nav");
      else if (m4.lastBottom > m4.navTop + 1) problems.push(`M4 content ends at ${m4.lastBottom}px, under the nav at ${m4.navTop}px`);
    } catch (e) {
      problems.push(String(e.message || e).split("\n")[0]);
    }
    const tag = `${viewport.width}x${viewport.height} ${route}`;
    if (problems.length) { failed += 1; console.log(`FAIL ${tag}: ${problems.join("; ")}`); } else console.log(`PASS ${tag}`);
    await page.close();
  }
  await context.close();
}
await browser.close();
console.log(failed ? `${failed} failed` : "all shell checks passed");
process.exit(failed);
