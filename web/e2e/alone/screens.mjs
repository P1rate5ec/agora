// Opens screens as signed-in members for web/e2e/alone.live.mjs and says what is wrong with them. A member who has one
// feature must never see a raw error, a dead end, or a way into a feature that is switched off.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { API, STATE, WEB } from "./stack.mjs";

const DESK = { width: 1280, height: 860 }, PHONE = { width: 390, height: 844 };
const RAW = /feature_unavailable|feature not enabled|internal server error|\[object |\bundefined\b|\bNaN\b|Traceback|\{"detail"/i;
const GONE = /^(not available yet|page not found|not found|this page (does not exist|is not here))/i;
/** An inbox that says what will bring something into it ("When someone names you, it shows here") needs no button. */
const WAITING = /^No feature queue|\bWhen .+\b(here|you)\b|\b(appears?|shows?|show up|shows up) here\b/;
/** Answers that are how a screen asks "is there one yet?", with a designed state for "no". */
const ASKING = [/^404 GET \/v1\/(vault\/keys\/|secondopinion\/expert$|proam\/profile$)/, /^409 GET \/v1\/surveys\/[^/]+\/take$/];
const trim = (s, n = 160) => String(s).replace(/\s+/g, " ").trim().slice(0, n);

export function screens({ browser, app, routes, enabled, module }) {
  const faults = new Map(); // text -> first place
  const seen = [];
  const fault = (where, what) => { const k = trim(what, 300); if (!faults.has(k)) faults.set(k, where); };
  const labels = app.FEATURES.filter((f) => !enabled.has(f.module) && f.label.includes(" ")).map((f) => f.label);
  const contexts = [];

  async function member(id, roles = "", viewport = DESK) {
    const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
    contexts.push(context);
    await context.addInitScript(([token, userId]) => sessionStorage.setItem("agora.session", JSON.stringify({ accessToken: token, kind: "dev", userId })),
      [`dev:${id}${roles ? `:${roles}` : ""}`, id]);
    const page = await context.newPage();
    page.setDefaultTimeout(20_000);
    const m = { id, page, at: "", from: "", width: "desktop" };
    const note = (what) => fault(`${m.at} (${m.width}${m.from ? `, from ${m.from}` : ""})`, what);
    page.on("pageerror", (e) => note(`page error: ${e.message}`));
    page.on("console", (c) => {
      if (c.type() === "error" && !/Failed to load resource/.test(c.text())) note(`console error: ${trim(c.text())}`);
    });
    page.on("requestfailed", (r) => { if (!/ABORTED/i.test(r.failure()?.errorText ?? "") && !/_rsc=/.test(r.url())) note(`request failed: ${r.method()} ${r.url().replace(API, "").replace(WEB, "")} ${r.failure()?.errorText}`); });
    page.on("response", async (r) => {
      if (r.status() < 400 || r.request().method() === "OPTIONS") return;
      const line = `${r.status()} ${r.request().method()} ${r.url().replace(API, "").replace(WEB, "")}`;
      if (ASKING.some((x) => x.test(line)) || (m.expect && m.expect.test(line))) return;
      note(`${line} ${trim(await r.text().catch(() => ""), 120)}`);
    });
    return m;
  }

  async function settle(page) {
    await page.waitForLoadState("networkidle", { timeout: 12_000 }).catch(() => undefined);
    await page.locator("#content [aria-busy=true]").filter({ visible: true }).first().waitFor({ state: "hidden", timeout: 8_000 }).catch(() => undefined);
  }
  async function open(m, path) {
    m.at = path;
    await m.page.goto(`${WEB}${path}`, { waitUntil: "domcontentloaded", timeout: 60_000 });
    await settle(m.page);
  }

  /** What is on the screen now, read once. */
  const read = (page) => page.evaluate(() => {
    const root = document.querySelector("#content") ?? document.querySelector("main") ?? document.body;
    const shown = (e) => !!(e.offsetParent || e.getClientRects().length) && getComputedStyle(e).visibility !== "hidden";
    const W = window.innerWidth;
    const wide = [...document.querySelectorAll("body *")].filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width && r.right > W + 1 && r.left < W && shown(e)
        && !e.closest("[data-scroll-x], .kit-hscroll, .tabs, [role=tablist], pre, code, table, .sr-only, [aria-hidden=true], .sidebar");
    });
    const ways = [...root.querySelectorAll("a[href], button, input, textarea, select, summary")]
      .filter((e) => shown(e) && !e.closest("[role=tablist], .page-back, .page-head .tag, .onboard-reminder"));
    const empties = [...root.querySelectorAll(".kit-empty")].filter(shown);
    return {
      h1: [...document.querySelectorAll("h1")].filter(shown).map((e) => e.innerText.trim())[0] ?? "",
      text: root.innerText, ways: ways.length,
      empties: empties.map((e) => e.innerText.replace(/\s+/g, " ").trim()),
      links: [...root.querySelectorAll("a[href]")].filter(shown).map((e) => ({ href: e.getAttribute("href"), text: (e.innerText || e.getAttribute("aria-label") || "").trim().slice(0, 60) })),
      nameless: [...root.querySelectorAll("button, a[href]")].filter((e) => shown(e) && !(e.textContent || "").trim() && !e.closest("[aria-hidden=true]") && !["aria-label", "aria-labelledby", "title"].some((a) => e.getAttribute(a)) && !(e.labels?.length) && !e.querySelector("[aria-label], img[alt]:not([alt=''])")).map((e) => e.outerHTML.slice(0, 120)),
      over: document.documentElement.scrollWidth - W, wide: wide.slice(0, 2).map((e) => `${e.tagName.toLowerCase()}.${String(e.className).split(" ")[0]}`),
    };
  });

  const inside = (href) => {
    if (!href || href.startsWith("#") || /^(mailto|tel|blob|data):/.test(href)) return null;
    const u = new URL(href, WEB);
    return u.origin === new URL(WEB).origin ? u : null;
  };
  /** Everything wrong with the screen as it stands; returns its links into the app. */
  async function inspect(m, state = "") {
    const s = await read(m.page).catch(() => null);
    const where = `${m.at}${state ? ` [${state}]` : ""} (${m.width})`;
    if (!s) { fault(where, "the screen could not be read"); return []; }
    if (/\/(signin|onboarding)/.test(m.page.url())) fault(where, `sent away to ${m.page.url().replace(WEB, "")}`);
    if (!s.h1) fault(where, "no heading");
    if (GONE.test(s.h1)) fault(where, `the screen says "${s.h1}"`);
    const raw = s.text.match(RAW);
    if (raw) fault(where, `raw text on the screen: "${trim(s.text.slice(Math.max(0, raw.index - 40), raw.index + 60))}"`);
    if (s.empties.length && !s.ways && !WAITING.test(s.empties[0])) fault(where, `empty screen with no next step: "${trim(s.empties[0])}"`);
    if (s.nameless.length) fault(where, `${s.nameless.length} button(s) or link(s) without a name: ${s.nameless[0]}`);
    if (s.over > 1) fault(where, `sticks out sideways by ${s.over} px: ${s.wide.join(", ")}`);
    for (const l of labels) if (new RegExp(`\\b${l}\\b`).test(s.text)) fault(where, `names a feature that is off: ${l}`);
    const links = [];
    for (const l of s.links) {
      const u = inside(l.href);
      if (!u) continue;
      const mod = app.moduleForPath(u.pathname);
      if (mod && !enabled.has(mod)) fault(where, `link "${l.text}" leads to ${u.pathname}, which belongs to ${mod} (off)`);
      else if (!routes.some((r) => r.re.test(u.pathname)) && !app.FEATURES.some((f) => u.pathname === `/${f.slug}`)) fault(where, `dead link "${l.text}" to ${u.pathname}`);
      links.push({ path: `${u.pathname}${u.search}`, mod });
    }
    return links;
  }

  /** One screen at both widths, every tab of it. */
  async function visit(m, path, { tabs = true } = {}) {
    m.width = "desktop";
    await m.page.setViewportSize(DESK);
    await open(m, path);
    const links = await inspect(m);
    seen.push(path);
    await shot(m, path);
    const names = tabs ? await m.page.locator("#content [role=tab]").filter({ visible: true }).allInnerTexts().catch(() => []) : [];
    for (let i = 0; i < Math.min(names.length, 9); i += 1) {
      await m.page.locator("#content [role=tab]").filter({ visible: true }).nth(i).click({ timeout: 5_000 }).catch(() => undefined);
      await settle(m.page);
      links.push(...await inspect(m, `tab ${trim(names[i], 30)}`));
      m.width = "phone";
      await m.page.setViewportSize(PHONE);
      await m.page.waitForTimeout(150);
      await inspect(m, `tab ${trim(names[i], 30)}`);
      if (i) await shot(m, `${path}-${names[i]}`);
      m.width = "desktop";
      await m.page.setViewportSize(DESK);
    }
    m.width = "phone";
    await m.page.setViewportSize(PHONE);
    await open(m, path);
    await inspect(m);
    await shot(m, path);
    m.width = "desktop";
    await m.page.setViewportSize(DESK);
    return links;
  }
  async function shot(m, name) {
    if (process.env.ALONE_SHOTS === "0") return;
    const dir = join(STATE, "shots", module || "launch");
    mkdirSync(dir, { recursive: true });
    await m.page.screenshot({ path: join(dir, `${m.width}-${name.replace(/[^a-z0-9]+/gi, "-").slice(0, 80)}.png`), fullPage: true }).catch(() => undefined);
  }

  const pattern = (path) => routes.find((r) => r.re.test(path.split("?")[0]))?.pattern ?? path;
  /** From these screens on, every screen of the walked modules that can be reached: up to `each` of one kind. */
  async function crawl(m, startPaths, { each = 2, max = 24, only = () => true } = {}) {
    const queue = startPaths.map((path) => ({ path, from: "" })), done = new Set(), kinds = new Map();
    while (queue.length && done.size < max) {
      const { path, from } = queue.shift();
      const key = path.replace(/[?&](q|sort)=[^&]*/g, "");
      if (done.has(key)) continue;
      const kind = `${pattern(path)}${path.includes("?") ? "?" : ""}`;
      if ((kinds.get(kind) ?? 0) >= each) continue;
      kinds.set(kind, (kinds.get(kind) ?? 0) + 1);
      done.add(key);
      m.from = from;
      for (const l of await visit(m, path)) if (l.mod && enabled.has(l.mod) && only(l)) queue.push({ path: l.path, from: path });
      m.from = "";
    }
    return [...done];
  }
  const close = async () => { for (const c of contexts.splice(0)) await c.close(); };
  return { member, open, inspect, visit, crawl, settle, shot, fault, faults, seen, close, read };
}
