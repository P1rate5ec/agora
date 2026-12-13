// Network-ranker live walk (matching/network.py, AGORA_MATCHING_RANKER=network on the test server). Test-only: the
// members' research community is SYNTHETIC and written by `python -m agora.modules.matching.devseed` (see
// infra/deploy/test-server/e2e.sh matching-network, which runs the seed between the two stages and --remove after).
//
// Stage "signin": six fresh Keycloak members sign in once (creates their Agora accounts, age check).
// Stage "walk" : the viewer (first seeded member) signs in and opens Discover at phone 390x844 and desktop 1280x860.
// The web app does not print the shelf name, so the shelf checks read the suggestions response the page itself
// loads (GET /v1/matching/suggestions); the cards are checked as the member sees them (order, links, "Why you match").
// Checked for the viewer: (a) the existing co-author is never a fresh suggestion: only shelf known_colleague, and last;
// (b) the member who shares two co-authors is the first of the network shelf (periphery_contact), and says "2 co-authors";
// (c) the same-topic member without shared co-authors is on the text shelf (same_shelf); (d) the unrelated member is
// on the text shelf below them. Exit code = number of failed steps.
// Env: AGORA_LIVE_WEB_URL, _API_URL, _KEYCLOAK_URL, _WEB_PASSWORD, AGORA_LIVE_MEMBERS (comma list of usernames),
// AGORA_LIVE_STAGE (signin|walk), AGORA_LIVE_SEED_ROLES (JSON [{role, account, user_id}] printed by the seed, walk stage).
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";

const require = createRequire(import.meta.url);
const env = process.env;
const [WEB, API, KC, PASSWORD] = [env.AGORA_LIVE_WEB_URL, env.AGORA_LIVE_API_URL, env.AGORA_LIVE_KEYCLOAK_URL, env.AGORA_LIVE_WEB_PASSWORD];
const MEMBERS = (env.AGORA_LIVE_MEMBERS || "").split(",").filter(Boolean);
const STAGE = env.AGORA_LIVE_STAGE || "walk";
const SHOTS = env.AGORA_LIVE_WEB_SHOTS || "/tmp/agora-matching-network";
let ROLES = [];
try { ROLES = JSON.parse(env.AGORA_LIVE_SEED_ROLES || "[]"); } catch { ROLES = []; }
if (!(WEB && API && KC && PASSWORD && MEMBERS.length >= 5) || (STAGE === "walk" && ROLES.length < 5)) {
  console.log("SKIP: needs a deployment, the seeded members and their roles (infra/deploy/test-server/e2e.sh matching-network)");
  process.exit(0);
}
const { chromium } = require("playwright");
mkdirSync(SHOTS, { recursive: true });
const PHONE = { width: 390, height: 844 };
const DESK = { width: 1280, height: 860 };
const results = [];
const check = (c, m) => { if (!c) throw new Error(m); };
async function step(name, fn) {
  const t0 = Date.now();
  try { await fn(); results.push({ name, ok: true }); console.log(`PASS ${name} (${Date.now() - t0} ms)`); return true; }
  catch (e) {
    results.push({ name, ok: false, why: String(e?.message ?? e).split("\n")[0] });
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 3).join(" | ")}`);
    return false;
  }
}

async function login(page, username) {
  await page.goto(`${WEB}/signin`);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL((u) => u.href.startsWith(KC), { timeout: 20000 });
  await page.fill("#username", username);
  await page.fill("#password", PASSWORD);
  await page.click("#kc-login");
}
async function firstSignIn(page, username) {
  await login(page, username);
  await page.getByText("One quick check").waitFor({ timeout: 30000 });
  await page.getByLabel("Date of birth").fill("1990-04-12");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding/, { timeout: 20000 });
}

const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });

if (STAGE === "signin") {
  for (const username of MEMBERS) {
    await step(`sign in and age check: ${username}`, async () => {
      const context = await browser.newContext({ viewport: DESK });
      try { await firstSignIn(await context.newPage(), username); } finally { await context.close(); }
    });
  }
} else {
  const viewer = ROLES.find((r) => r.role === "viewer");
  const idOf = (role) => ROLES.find((r) => r.role === role)?.user_id;
  const [colleague, bridge, weak, text, unrelated] = ["colleague", "bridge", "weak", "text", "unrelated"].map(idOf);
  const context = await browser.newContext({ viewport: DESK });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(`pageerror ${e.message}`.slice(0, 200)));
  page.on("response", (r) => { if (r.url().startsWith(API) && r.status() >= 400) errors.push(`${r.status()} ${r.url().slice(API.length)}`); });
  await step("viewer signs in", async () => {
    await login(page, viewer.account);
    await page.waitForURL((u) => u.href.startsWith(WEB), { timeout: 30000 });
    await page.waitForLoadState("networkidle").catch(() => undefined);
  });
  for (const [vw, size] of [["phone", PHONE], ["desktop", DESK]]) {
    await step(`discover shows the network shelf as designed [${vw}]`, async () => {
      await page.setViewportSize(size);
      const loaded = page.waitForResponse((r) => r.url().startsWith(`${API}/v1/matching/suggestions`) && r.request().method() === "GET", { timeout: 30000 });
      await page.goto(`${WEB}/discover`);
      const items = (await (await loaded).json()).items;
      await page.locator("article").first().waitFor({ timeout: 20000 });
      const toggle = page.getByRole("button", { name: "Show as list" });  // a phone shows one card at a time
      if (await toggle.isVisible()) await toggle.click();
      await page.screenshot({ path: `${SHOTS}/matching-network-${vw}.png`, fullPage: true });
      const shelf = Object.fromEntries(items.map((i) => [i.user_id, i.shelf]));
      check(items.every((i) => i.shelf), "a card has no shelf: the viewer fell back to the classic ranker (is AGORA_MATCHING_RANKER=network set, and does the viewer have a known author identity?)");
      // the cards as shown, in order, by the member id in the name link
      const shown = await page.$$eval("article.dc-card", (cards) => cards.map((c) => ({
        href: c.querySelector(".dc-name a")?.getAttribute("href") || "", why: c.querySelector(".dc-why")?.textContent || "" })));
      const ids = shown.map((c) => decodeURIComponent(c.href.split("/").pop()));
      const pos = (id) => ids.indexOf(id);
      const why = (id) => shown[pos(id)]?.why ?? "";
      check(!ids.includes(viewer.user_id), "the viewer sees themselves");
      // (a) the existing co-author: never fresh, only as a known colleague and after everyone else
      if (pos(colleague) >= 0) {
        check(shelf[colleague] === "known_colleague", `colleague is on shelf ${shelf[colleague]}`);
        check(pos(colleague) === ids.length - 1, `colleague is at place ${pos(colleague) + 1} of ${ids.length}, not last`);
      }
      check(Object.entries(shelf).every(([id, s]) => s !== "known_colleague" || id === colleague), "someone else is a known colleague");
      // (b) two shared co-authors, never published together: first of the network shelf
      check(shelf[bridge] === "periphery_contact", `bridge member is on shelf ${shelf[bridge]}`);
      const network = ids.filter((id) => shelf[id] === "periphery_contact");
      check(network[0] === bridge, "the member with two shared co-authors is not first on the network shelf");
      check(/2 co-authors/i.test(why(bridge)), `bridge "why you match" does not say 2 co-authors: "${why(bridge)}"`);
      if (weak && pos(weak) >= 0) check(pos(bridge) < pos(weak), "one shared co-author ranks above two");
      // (c) same topic, no shared co-author: text shelf, no co-author claim
      check(shelf[text] === "same_shelf", `same-topic member is on shelf ${shelf[text]}`);
      check(!/co-author/i.test(why(text)), `same-topic card claims co-authors: "${why(text)}"`);
      // (d) unrelated: text shelf, below the same-topic member
      if (pos(unrelated) >= 0) {
        check(shelf[unrelated] === "same_shelf", `unrelated member is on shelf ${shelf[unrelated]}`);
        check(pos(text) >= 0 && pos(text) < pos(unrelated), "the unrelated member ranks above the same-topic member");
      }
      console.log(`  ${vw}: order ${ids.map((id) => `${ROLES.find((r) => r.user_id === id)?.role ?? "?"}:${shelf[id]}`).join(", ")}`);
    });
  }
  if (errors.length) console.log(`  console/API errors: ${[...new Set(errors)].join("; ")}`);
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} steps passed`);
for (const f of failed) console.log(`  failed: ${f.name}: ${f.why}`);
process.exit(failed.length);
