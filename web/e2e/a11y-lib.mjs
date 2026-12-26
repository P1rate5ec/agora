// Shared checks for the whole-product accessibility walk (a11y.mock.mjs).
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const AXE = readFileSync(path.join(HERE, "..", "node_modules", "axe-core", "axe.min.js"), "utf8");
const MANIFEST = JSON.parse(readFileSync(path.join(HERE, "..", "..", "services", "agora", "release_manifest.json"), "utf8"));
export const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const EXTRA = ["heading-order", "landmark-one-main", "landmark-unique", "landmark-no-duplicate-banner",
  "landmark-no-duplicate-contentinfo", "region", "page-has-heading-one", "empty-heading"];

/** Every module on, with the admin parts of the staff screens shown (mock mode reads these from localStorage). */
export async function allOn(context) {
  const mods = Object.keys(MANIFEST.modules);
  await context.addInitScript((m) => {
    try {
      window.localStorage.setItem("agora.mockFeatures", JSON.stringify(Object.fromEntries(m.map((k) => [k, "ga"]))));
      window.localStorage.setItem("agora.mockAdmin", "1");
    } catch { /* storage off */ }
  }, mods);
}

export async function open(page, route) {
  await page.goto(`${WEB}${route}`, { waitUntil: "networkidle", timeout: 60000 });
  await page.addStyleTag({ content: "nextjs-portal{display:none!important}" });
  await page.waitForTimeout(200);
}

export async function runAxe(page, { only, context } = {}) {
  if (!(await page.evaluate(() => !!window.axe))) await page.addScriptTag({ content: AXE });
  return page.evaluate(async ({ tags, extra, only, context }) => {
    const opts = only ? { runOnly: { type: "rule", values: only } }
      : { runOnly: { type: "tag", values: tags } };
    const res = [(await window.axe.run(context || document, { ...opts, resultTypes: ["violations"] })).violations];
    if (!only && !context) res.push((await window.axe.run(document, { runOnly: { type: "rule", values: extra }, resultTypes: ["violations"] })).violations);
    return res.flat().map((v) => `axe ${v.id} (${v.nodes.length}): ${v.nodes.slice(0, 3).map((x) => `${x.target.join(" ")} [${(x.any?.[0]?.message || x.all?.[0]?.message || "").slice(0, 100)}]`).join(" | ")}`);
  }, { tags: TAGS, extra: EXTRA, only: only || null, context: context || null });
}

/** Reflow (1.4.10), target size (2.5.8, and 44 px on phones), accessible names that repeat, in-page rules. */
const PAGE = (width) => {
  const out = [];
  const desc = (el) => `${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]} "${(el.getAttribute("aria-label") || el.textContent || el.getAttribute("placeholder") || "").trim().replace(/\s+/g, " ").slice(0, 30)}"`;
  const shown = (el) => {
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none" || Number(cs.opacity) === 0) return false;
    if (el.closest(".sr-only, [aria-hidden='true'], [inert], [hidden]")) return false;
    const d = el.closest("details:not([open])");
    if (d && !el.closest("summary")) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  };
  if (document.documentElement.scrollWidth > width + 1) {
    const wide = [...document.querySelectorAll("main *")].filter((el) => shown(el) && el.getBoundingClientRect().right > width + 1).slice(0, 3).map(desc);
    out.push(`reflow: page scrolls sideways (${document.documentElement.scrollWidth} > ${width}): ${wide.join(", ")}`);
  }
  const els = [...document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=switch], [role=radio]")].filter((el) => shown(el) && !el.disabled);
  const boxes = els.map((el) => (el.matches("input[type=checkbox], input[type=radio]") && el.closest("label") ? el.closest("label") : el).getBoundingClientRect());
  const small = [];
  els.forEach((el, i) => {
    if (el.matches("input[type=file]")) return;
    const r = boxes[i];
    const cs = getComputedStyle(el);
    const bare = !parseFloat(cs.paddingTop) && !parseFloat(cs.borderTopWidth) && /rgba\(0, 0, 0, 0\)|transparent/.test(cs.backgroundColor)
      && [...el.children].every((c) => getComputedStyle(c).display.startsWith("inline") || c.matches(".sr-only"));
    const inlineText = el.tagName === "A" && (cs.display === "inline" || bare);
    if (r.width < 23.5 || r.height < 23.5) {
      // Spacing exception: a 24 px circle on its centre touches no other target.
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const crowded = boxes.some((b, j) => j !== i && els[j] !== el && !el.contains(els[j]) && !els[j].contains(el)
        && Math.hypot(Math.max(b.left - cx, 0, cx - b.right), Math.max(b.top - cy, 0, cy - b.bottom)) < 12);
      if (crowded && !(el.tagName === "A" && cs.display === "inline")) small.push(`target under 24px: ${desc(el)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    } else if (width <= 860 && el.closest("main") && !inlineText) {
      const iconOnly = !(el.textContent || "").replace(/[\s×⋯…↻▾✓+−-]/g, "").trim() || el.classList.contains("kit-icon-btn");
      if (!el.matches("input[type=checkbox], input[type=radio]") && (r.height < 43.5 || (iconOnly && r.width < 43.5))) small.push(`target under 44px: ${desc(el)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
  });
  return out.concat([...new Set(small)].slice(0, 6));
};

/** Text spacing (1.4.12): with the required overrides no text is clipped. */
const SPACING = async () => {
  const style = document.createElement("style");
  style.textContent = "*{line-height:1.5!important;letter-spacing:.12em!important;word-spacing:.16em!important}p{margin-bottom:2em!important}";
  const clipped = () => [...document.querySelectorAll("body *")].filter((el) => {
    const cs = getComputedStyle(el);
    if (cs.overflow === "visible" || /auto|scroll/.test(cs.overflow + cs.overflowX + cs.overflowY)) return false;
    if (cs.textOverflow === "ellipsis" || cs.webkitLineClamp !== "none") return false;
    if (!el.textContent.trim() || el.closest(".sr-only, [aria-hidden='true'], [inert], textarea, select")) return false;
    if (el.clientWidth < 8 || el.clientHeight < 8) return false;
    return el.scrollHeight > el.clientHeight + 4 || el.scrollWidth > el.clientWidth + 4;
  });
  const before = new Set(clipped());
  document.head.append(style);
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const after = clipped().filter((el) => !before.has(el)).map((el) => `text spacing clips: ${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]} "${el.textContent.trim().slice(0, 30)}"`);
  style.remove();
  return [...new Set(after)].slice(0, 4);
};

export async function audit(page, route, width, themes) {
  const problems = [];
  let links = [], title = "";
  try {
    await open(page, route);
    title = await page.title();
    links = await page.evaluate(() => [...document.querySelectorAll("a[href^='/']")].map((a) => a.getAttribute("href").split("#")[0]));
    for (let i = 0; i < themes.length; i += 1) {
      // Every property transitions for 0.01 ms under reduced motion, so wait two frames before reading colours.
      await page.evaluate(async (t) => {
        document.documentElement.setAttribute("data-theme", t);
        for (let f = 0; f < 3; f += 1) await new Promise((r) => requestAnimationFrame(r));
      }, themes[i]);
      await page.waitForTimeout(60);
      const got = await runAxe(page, i ? { only: ["color-contrast", "link-in-text-block"] } : {});
      problems.push(...got.map((g) => `[${themes[i]}] ${g}`));
    }
    problems.push(...await page.evaluate(PAGE, width));
    problems.push(...await page.evaluate(SPACING));
  } catch (e) {
    problems.push(String(e.message || e).split("\n")[0]);
  }
  return { problems, links, title };
}
