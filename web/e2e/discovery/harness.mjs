// Shared by web/e2e/discovery.live.mjs: seeded members, steps, screen checks and the report.
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const env = process.env;
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const VIEWPORTS = { phone: { width: 390, height: 844 }, desktop: { width: 1280, height: 860 } };

export async function createHarness() {
  const { chromium } = require("playwright");
  const WEB = env.AGORA_LIVE_WEB_URL.replace(/\/$/, "");
  const API = env.AGORA_LIVE_API_URL.replace(/\/$/, "");
  const SHOTS = env.AGORA_LIVE_WEB_SHOTS || "/tmp/agora-discovery";
  mkdirSync(SHOTS, { recursive: true });
  const venv = join(ROOT, "services/.venv/bin/python");
  const python = env.AGORA_DISCOVERY_PYTHON || (existsSync(venv) ? venv : "python3");
  const py = (...args) => {
    const out = execFileSync(python, [join(ROOT, "scripts/discovery_seed.py"), ...args], { encoding: "utf8" });
    return JSON.parse(out.trim().split("\n").pop());
  };
  const browser = await chromium.launch();
  const results = [];
  const noise = [];
  const overflow = [];
  let members = {};

  const h = {
    WEB, API, py, seed: null, width: "phone", flowName: "", stepName: "", failedFlow: false,
    reset(width) {
      h.width = width;
      h.seed = py("seed", `${Date.now().toString(36).slice(-4)}${width[0]}`, "--reset");
      console.log(`\n=== ${width} (${VIEWPORTS[width].width}px)`);
    },
    id: (key) => h.seed.ids[key],
    name: (key) => h.seed.names[key],
    group: (key) => h.seed.groups[key],

    /** A signed-in page for a seeded member (or `null` = a visitor without an account). */
    async member(key, role = "") {
      const slot = key ?? "visitor";
      if (members[slot]) return members[slot].page;
      const context = await browser.newContext({ viewport: VIEWPORTS[h.width], deviceScaleFactor: 1 });
      context.setDefaultTimeout(30_000);
      if (key) {
        const uid = h.id(key);
        await context.addInitScript(([token, userId]) => {
          sessionStorage.setItem("agora.session", JSON.stringify({ accessToken: token, kind: "dev", userId }));
        }, [`dev:${uid}${role ? `:${role}` : ""}`, uid]);
      }
      const page = await context.newPage();
      const note = (kind, text) => noise.push({ at: `${h.width} ${h.flowName}: ${h.stepName}`, who: slot, kind, text: text.slice(0, 260) });
      page.on("pageerror", (e) => note("pageerror", e.message));
      page.on("console", (m) => { if (m.type() !== "error" || /Failed to load resource/.test(m.text())) return;
        // a screenshot taken while the page hydrates adds caret-color to inputs; React then reports a false mismatch
        if (/hydrated but some attributes/.test(m.text()) && m.args().length && /caret-color/.test(m.text())) return;
        note("console", m.text());
      });
      page.on("requestfailed", (r) => {
        const why = r.failure()?.errorText ?? "";
        if (!/ABORTED/i.test(why)) note("requestfailed", `${r.method()} ${r.url()} ${why}`);
      });
      page.on("response", async (r) => {
        if (r.status() < 400 || r.request().method() === "OPTIONS") return;
        const body = await r.text().catch(() => "");
        if (r.status() === 404 && body.includes("feature not enabled")) return; // the shell probing switched-off tools
        note("http", `${r.status()} ${r.request().method()} ${r.url().replace(API, "")} ${body.slice(0, 160)}`);
      });
      members[slot] = { context, page };
      return page;
    },
    async closeMembers() {
      for (const m of Object.values(members)) await m.context.close();
      members = {};
    },

    async go(page, path) {
      await page.goto(`${WEB}${path}`, { waitUntil: "domcontentloaded", timeout: 180_000 });
      await h.settle(page);
    },
    async settle(page) {
      await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => undefined);
      await page.locator("[aria-busy=true]").filter({ visible: true }).first().waitFor({ state: "hidden", timeout: 10_000 }).catch(() => undefined);
    },
    /** The text is on screen. */
    async see(page, text, timeout = 15_000) {
      const where = page.getByText(text).filter({ visible: true }).first();
      try { await where.waitFor({ timeout }); } catch { throw new Error(`did not see ${text}`); }
    },
    async gone(page, text) {
      await page.waitForTimeout(400);
      if (await page.getByText(text).filter({ visible: true }).count()) throw new Error(`still shows ${text}`);
    },
    button: (page, name) => page.getByRole("button", { name }).filter({ visible: true }).first(),
    async click(page, name) {
      await h.button(page, name).click();
      await h.settle(page);
    },
    async tab(page, name) {
      await page.getByRole("tab", { name }).or(page.getByRole("button", { name })).filter({ visible: true }).first().click();
      await h.settle(page);
    },
    fill: (page, label, value) => page.getByLabel(label).filter({ visible: true }).first().fill(value),
    /** The kit's Select: a button that opens a list of options. */
    async pick(page, label, option) {
      await page.getByLabel(label).filter({ visible: true }).first().click();
      await page.getByRole("option", { name: option }).first().click();
    },

    async check(page, label) {
      const w = await page.evaluate(() => {
        const W = window.innerWidth;
        const out = [...document.querySelectorAll("body *")].filter((e) => {
          const r = e.getBoundingClientRect();
          if (!(r.width && r.right > W + 1 && r.left < W)) return false;
          if (getComputedStyle(e).visibility === "hidden") return false;
          return !e.closest("[data-scroll-x], .kit-hscroll, .tabs, [role=tablist], pre, code, table, .sr-only, [aria-hidden=true]");
        }).slice(0, 3).map((e) => `${e.tagName.toLowerCase()}.${String(e.className).split(" ")[0]} "${(e.textContent || "").trim().slice(0, 30)}"`);
        return { scroll: document.documentElement.scrollWidth - W, out };
      }).catch(() => null);
      if (w && (w.scroll > 1 || w.out.length)) overflow.push(`${h.width} ${label} ${page.url().replace(WEB, "")} +${w.scroll}px ${w.out.join(", ")}`);
    },
    async shot(page, label) {
      await page.screenshot({ path: `${SHOTS}/${h.width}-${label.replace(/[^a-z0-9]+/gi, "-")}.png`, fullPage: true }).catch(() => undefined);
    },

    /** One step. After a failed step the rest of its flow is skipped (they would only fail for the same reason). */
    async step(name, fn) {
      const full = `${h.flowName}: ${name}`;
      if (h.failedFlow) { results.push({ width: h.width, flow: h.flowName, name, state: "skip" }); return; }
      h.stepName = name;
      try {
        await fn();
        results.push({ width: h.width, flow: h.flowName, name, state: "pass" });
        console.log(`PASS [${h.width}] ${full}`);
        for (const [who, m] of Object.entries(members)) {
          if (m.page.url() === "about:blank") continue;
          await h.check(m.page, full);
          await h.shot(m.page, `${full}-${who}`);
        }
      } catch (e) {
        h.failedFlow = true;
        const why = String(e?.message ?? e).split("\n").slice(0, 3).join(" | ").slice(0, 300);
        results.push({ width: h.width, flow: h.flowName, name, state: "FAIL", why });
        console.log(`FAIL [${h.width}] ${full}: ${why}`);
        for (const [who, m] of Object.entries(members)) await h.shot(m.page, `FAIL-${full}-${who}`);
      }
    },
    /** A check that is reported and counted as failed, but does not stop the flow. */
    async soft(name, fn) {
      if (h.failedFlow) return;
      try {
        await fn();
        results.push({ width: h.width, flow: h.flowName, name, state: "pass" });
        console.log(`PASS [${h.width}] ${h.flowName}: ${name}`);
      } catch (e) {
        const why = String(e?.message ?? e).split("\n")[0].slice(0, 300);
        results.push({ width: h.width, flow: h.flowName, name, state: "FAIL", why });
        console.log(`FAIL [${h.width}] ${h.flowName}: ${name}: ${why}`);
      }
    },
    async flow(name, fn) {
      h.flowName = name;
      h.failedFlow = false;
      try { await fn(); } catch (e) { await h.step("flow setup", async () => { throw e; }); }
      // fresh pages for the next flow: nothing typed or open carries over
      await h.closeMembers();
    },

    async report() {
      const failed = results.filter((r) => r.state === "FAIL");
      const table = {};
      for (const r of results) {
        const cell = ((table[r.flow] ??= {})[r.width] ??= { pass: 0, FAIL: 0, skip: 0 });
        cell[r.state] += 1;
      }
      console.log("\nflow | width | passed/steps");
      for (const [flow, byWidth] of Object.entries(table)) {
        for (const [width, c] of Object.entries(byWidth)) console.log(`${flow} | ${width} | ${c.pass}/${c.pass + c.FAIL + c.skip}`);
      }
      console.log(`\nsideways overflow (${overflow.length}):\n${[...new Set(overflow)].join("\n")}`);
      console.log(`\nconsole errors and failed requests (${noise.length}):`);
      for (const n of noise) console.log(`[${n.who}] ${n.at} | ${n.kind} ${n.text}`);
      writeFileSync(`${SHOTS}/results.json`, JSON.stringify({ results, overflow, noise }, null, 1));
      await browser.close();
      return failed.length;
    },
  };
  return h;
}
