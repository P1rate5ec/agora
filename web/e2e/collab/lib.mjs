// Shared by the collab live walks: sign in (dev auth), one browser context per member, watch for surprises.
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
export const WEB = process.env.AGORA_LIVE_WEB_URL;
export const API = process.env.AGORA_LIVE_API_URL;
export const RUN = Date.now().toString(36).slice(-5);
export const PHONE = { width: 390, height: 844 };
export const DESK = { width: 1280, height: 900 };
// Search asks a few flagged-off features on every page; not the business of these walks.
const NOISE = /^404 GET \/v1\/(grantshelf\/search|labrefs\/labs|folklore\/entries|humanhand\/categories)/;

export async function start(name) {
  if (!WEB || !API) {
    console.log("SKIP: set AGORA_LIVE_WEB_URL and AGORA_LIVE_API_URL");
    process.exit(0);
  }
  const { chromium } = require("playwright");
  const browser = await chromium.launch();
  const surprises = [];  // page errors and API refusals nobody expected
  let failed = 0;

  async function member(id, viewport = DESK) {
    const context = await browser.newContext({ viewport });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    // push RegExps that match "STATUS METHOD /v1/path"; the start: home calls of modules that are not switched on
    const m = { id, page, expected: [/^429 /, /^404 GET \/v1\/(grantshelf|folklore|labrefs|humanhand)\//] };
    page.on("pageerror", (e) => surprises.push(`${id} pageerror ${e.message.slice(0, 200)}`));
    page.on("response", (r) => {
      if (!r.url().startsWith(API) || r.status() < 400) return;
      const line = `${r.status()} ${r.request().method()} ${r.url().slice(API.length)}`;
      if (!NOISE.test(line) && !m.expected.some((x) => x.test(line))) surprises.push(`${id} ${line}`);
    });
    for (let n = 1; ; n += 1) {  // typing before the page is alive is lost: wait, and try again
      await page.goto(`${WEB}/signin`, { waitUntil: "networkidle", timeout: 90000 });
      if (/home|onboarding/.test(page.url())) break;
      await page.locator("#dev-user").fill(id);
      await page.locator("#dev-user").press("Enter");
      if (await page.waitForURL(/home|onboarding/, { timeout: 30000, waitUntil: "commit" }).then(() => true, () => false)) break;
      if (n === 3) throw new Error(`could not sign in as ${id}, still at ${page.url()}`);
    }
    await page.getByRole("button", { name: /^i accept$/i }).click({ timeout: 8000 }).catch(() => undefined);
    let refused = false;  // over the per-member rate limit: several walks may use the same people
    page.on("response", (r) => { if (r.status() === 429) refused = true; });
    m.go = async (path) => {
      for (let n = 0; n < 5; n += 1) {
        refused = false;
        await page.goto(`${WEB}${path}`, { waitUntil: "networkidle", timeout: 90000 });
        if (!refused) return;
        await page.waitForTimeout(20000);
      }
    };
    m.api = async (method, path, body) => {
      const ask = () => fetch(`${API}/v1${path}`, {
        method, headers: { authorization: `Bearer dev:${id}`, "content-type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      let r = await ask();
      for (let n = 0; r.status === 429 && n < 4; n += 1) { await page.waitForTimeout(20000); r = await ask(); }
      return { status: r.status, body: await r.json().catch(() => null) };
    };
    return m;
  }

  async function step(title, fn) {
    try {
      await fn();
      console.log(`PASS ${title}`);
    } catch (e) {
      failed += 1;
      console.log(`FAIL ${title}: ${String(e?.message ?? e).split("\n").slice(0, 4).join(" | ")}`);
      let i = 0;
      for (const c of browser.contexts()) for (const p of c.pages()) await p.screenshot({ path: `/tmp/${name}-fail-${failed}-${i++}.png` }).catch(() => undefined);
    }
  }

  async function finish() {
    await step("no page errors or unexpected API refusals", async () => {
      if (surprises.length) throw new Error(surprises.join(" ; ").slice(0, 1500));
    });
    await browser.close();
    process.exit(failed);
  }

  return { member, step, finish };
}

/** False only in scripts/feature_alone.sh, for a module that is not open there: its steps are not part of the walk. */
export const isOn = (module) => process.env.AGORA_ALONE !== "1" || (process.env.AGORA_FEATURES_ENABLED ?? "").split(",").includes(module);

/** No sideways scrolling. */
export async function fits(page) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  if (over > 1) throw new Error(`page is ${over}px wider than the screen at ${page.url()}`);
}

/** Choose an option of a kit Select by its field label (popover on a desk, sheet on a phone). */
export async function pick(scope, label, option) {
  const page = scope.page?.() ?? scope;
  await scope.getByRole("combobox", { name: label }).click();
  await page.getByRole("option", { name: option }).first().click();
}

/** The test payment provider says that this checkout (the answer of POST .../checkout) was paid. Dev servers only. */
export async function payTest(checkout) {
  const { createHmac } = await import("node:crypto");
  const ref = `fake_cs_${checkout.checkout_id}`;
  const body = JSON.stringify({ id: `evt_paid_${ref}`, kind: "paid", ref, checkout_id: checkout.checkout_id, amount_minor: checkout.amount_minor, currency: checkout.currency });
  const r = await fetch(`${API}/v1/payments/webhooks/fake`, { method: "POST", body, headers: { "x-fake-signature": createHmac("sha256", "fake-webhook-secret").update(body).digest("hex") } });
  if (!r.ok) throw new Error(`test payment refused: ${r.status} ${await r.text()}`);
}
