// The states behind the screens, in MOCK mode with every feature on: each tab, each button that opens a dialog, sheet or
// menu (focus moves in, Escape closes, focus comes back), forms sent empty, and the error / empty / slow states.
//   AGORA_SMOKE_WEB_URL=http://localhost:3000 node e2e/a11y-deep.mock.mjs
import { createRequire } from "node:module";
import { ROUTES } from "./a11y-routes.mjs";
import { allOn, open, runAxe } from "./a11y-lib.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const routes = process.env.AGORA_A11Y_ROUTES ? process.env.AGORA_A11Y_ROUTES.split(",") : ROUTES;
const width = Number(process.env.AGORA_A11Y_WIDTH || 1280);
const theme = process.env.AGORA_A11Y_THEME || "dark";
const STATES = (process.env.AGORA_A11Y_STATES || "tabs,dialogs,forms,error,empty,slow").split(",");
const SKIP = /sign ?out|log ?out|delete|close account|wipe|remove/i;

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: 860 }, reducedMotion: "reduce" });
await allOn(context);
await context.addInitScript((t) => { try { window.localStorage.setItem("agora.theme", t); } catch { /* storage off */ } }, theme);
const page = await context.newPage();
page.setDefaultTimeout(5000);
const say = (route, what, list) => { if (list.length) { failed += 1; console.log(`FAIL ${route} [${what}]:\n  - ${list.slice(0, 6).join("\n  - ")}`); } };
const settle = () => page.waitForTimeout(150);

async function forms(route, what) {
  // Send every visible form empty: the browser's own check or an error tied to the field must result, and axe stays clean.
  const n = await page.locator("#content form:visible, main form:visible").count();
  for (let i = 0; i < Math.min(n, 4); i += 1) {
    const form = page.locator("#content form:visible, main form:visible").nth(i);
    const btn = form.locator("button[type=submit]:enabled, button:not([type]):enabled").first();
    if (!(await btn.count())) continue;
    const name = (await btn.textContent())?.trim() || "submit";
    if (SKIP.test(name)) continue;
    await btn.click({ timeout: 2000 }).catch(() => {});
    await settle();
    const quiet = await page.evaluate(() => {
      const bad = [];
      for (const el of document.querySelectorAll("[aria-invalid=true]")) if (!el.getAttribute("aria-describedby") && !el.getAttribute("aria-errormessage")) bad.push(`invalid field without its error text: ${el.id || el.getAttribute("name") || el.tagName}`);
      for (const el of document.querySelectorAll(".alert-error, .alert-error-text, .kit-error")) {
        if (!el.closest("[role=alert], [role=status], [aria-live], [role=note]") && !el.id) bad.push(`error text nobody announces: "${el.textContent.trim().slice(0, 50)}"`);
      }
      return bad;
    });
    say(route, `${what} form "${name}" sent empty`, [...quiet, ...(await runAxe(page))]);
  }
}

for (const route of routes) {
  try {
    await open(page, route);
    if (STATES.includes("tabs")) {
      const tabs = await page.locator("main [role=tab]:visible").count();
      for (let i = 1; i < Math.min(tabs, 9); i += 1) {
        const tab = page.locator("main [role=tab]:visible").nth(i);
        const name = (await tab.textContent().catch(() => ""))?.trim();
        await tab.click().catch(() => {});
        await page.waitForTimeout(350);
        say(route, `tab ${name}`, await runAxe(page));
        if (STATES.includes("forms")) await forms(route, `tab ${name}`);
      }
    }
    if (STATES.includes("forms")) { await open(page, route); await forms(route, "page"); }
    if (STATES.includes("dialogs")) {
      await open(page, route);
      const openers = "main button:visible:enabled:not([type=submit]):not([role=tab]), main summary:visible";
      const count = await page.locator(openers).count();
      const seen = new Set();
      for (let i = 0; i < Math.min(count, 25); i += 1) {
        const btn = page.locator(openers).nth(i);
        const name = ((await btn.getAttribute("aria-label").catch(() => null)) || (await btn.textContent().catch(() => "")) || "").trim().slice(0, 40);
        if (seen.has(name) || SKIP.test(name)) continue;
        seen.add(name);
        const before = page.url();
        const h = await btn.elementHandle().catch(() => null);
        if (!h) continue;
        const had = await page.locator("[role=dialog]:visible, [role=menu]:visible, [role=listbox]:visible").count();
        await h.focus().catch(() => {});
        await page.keyboard.press("Enter");
        await settle();
        if (page.url().split("#")[0] !== before.split("#")[0]) { await open(page, route); continue; }
        const layer = await page.locator("[role=dialog]:visible, [role=menu]:visible, [role=listbox]:visible").count();
        if (layer > had) {
          const bad = [];
          const inside = await page.evaluate(() => !!document.activeElement?.closest("[role=dialog], [role=menu], [role=listbox]"));
          if (!inside) bad.push("focus did not move into it");
          bad.push(...(await runAxe(page)));
          await page.keyboard.press("Escape");
          await page.waitForTimeout(350);
          if ((await page.locator("[role=dialog]:visible, [role=menu]:visible, [role=listbox]:visible").count()) > had) bad.push("Escape does not close it");
          else if (!(await h.evaluate((el) => document.activeElement === el || !el.isConnected))) bad.push(`focus does not come back (on ${await page.evaluate(() => document.activeElement?.tagName)})`);
          say(route, `layer from "${name}"`, bad);
          await open(page, route);
        } else {
          // Opened something in place (a form, a disclosure): it must pass too, and focus must not fall to <body>.
          const lost = await page.evaluate(() => document.activeElement === document.body);
          say(route, `after "${name}"`, [...(lost ? ["focus lost to the top of the page"] : []), ...(await runAxe(page))]);
          if (STATES.includes("forms")) await forms(route, `after "${name}"`);
          await open(page, route);
        }
      }
    }
    for (const state of ["error", "empty", "slow"].filter((s) => STATES.includes(s))) {
      await open(page, `${route}${route.includes("?") ? "&" : "?"}mockState=${state}`);
      say(route, state, await runAxe(page));
      await page.evaluate(() => sessionStorage.removeItem("agora.mockState"));
    }
  } catch (e) {
    say(route, "walk", [String(e.message || e).split("\n")[0]]);
  }
  console.log(`done ${route}`);
}
await browser.close();
console.log(failed ? `${failed} failed` : "deep states passed");
process.exit(failed ? 1 : 0);
