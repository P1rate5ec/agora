// Getting in, walked in MOCK mode at 320, 768 and 1440 px: the invite link (bad, incomplete and working codes), signing
// in without a place (invite-only, paused, full), the one-time step with an invite and the terms, a group link opened
// without an account, the "terms changed" notice, and the staff invite screen. Checks on each screen: no sideways
// scrolling, 44px controls, a visible focus ring, results announced, and that the code leaves the address bar.
// Build and run as waitlist.mock.mjs (NEXT_PUBLIC_API_MOCK=1 NEXT_PUBLIC_DEV_AUTH=1), then
//   AGORA_SMOKE_WEB_URL=http://localhost:3000 NODE_PATH=<dir with playwright> node web/e2e/invite.mock.mjs
// Env: AGORA_SMOKE_WEB_URL, AGORA_SMOKE_SHOTS, AGORA_SMOKE_CHROMIUM. Exit code = failed viewports.
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { staffOn } from "./staff-mock.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const SHOTS = process.env.AGORA_SMOKE_SHOTS || "";
const CODE = "AGORA-ABCDE-FGHJK-MNPQR-STVWX"; // the mock takes any well-formed code, except 00000-...
const USED = "AGORA-00000-FGHJK-MNPQR-STVWX";
const VIEWPORTS = [
  { name: "phone-320x640", viewport: { width: 320, height: 640 }, isMobile: true, hasTouch: true },
  { name: "tablet-768x1024", viewport: { width: 768, height: 1024 }, isMobile: false, hasTouch: true },
  { name: "desktop-1440x900", viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false },
];

function check(cond, what) {
  if (!cond) throw new Error(what);
}

async function walk(browser, vp) {
  const errors = [];
  const contexts = [];
  /** A fresh browser: nothing saved from the part before. */
  const fresh = async () => {
    const context = await browser.newContext({ viewport: vp.viewport, isMobile: vp.isMobile, hasTouch: vp.hasTouch });
    contexts.push(context);
    const page = await context.newPage();
    page.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 200)));
    page.setDefaultTimeout(20000);
    return page;
  };
  const go = (page, path) => page.goto(`${WEB}${path}`, { waitUntil: "networkidle" });
  const look = async (page, name, scope = "main") => {
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(over <= 1, `${name}: page scrolls sideways by ${over}px`);
    if (vp.hasTouch) {
      const small = await page.locator(`${scope} button, ${scope} a.btn, ${scope} input:not([type=checkbox]), ${scope} label.check`)
        .evaluateAll((els) => els.filter((e) => e.offsetParent !== null).map((e) => [e.getBoundingClientRect().height, e.id || e.textContent.trim().slice(0, 30)])
          .filter(([h]) => h < 43.5));
      check(small.length === 0, `${name}: small targets ${JSON.stringify(small)}`);
    }
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/invite-${vp.name}-${name}.png`, fullPage: true });
  };
  const alertText = (page) => page.locator("main [role=alert]").first().innerText();
  const devSignIn = async (page) => { await page.locator(".entry-panel form button[type=submit]").click(); };

  try {
    // 1. The invite link.
    let page = await fresh();
    await go(page, `/invite#code=${USED}`);
    await page.getByRole("heading", { name: "This invite does not work" }).waitFor();
    check(!page.url().includes("code="), "the code stays in the address bar");
    await look(page, "used");
    const field = page.getByLabel("Invite code");
    await field.fill("AGORA-ABC");
    await page.getByRole("button", { name: "Use this invite" }).click();
    check((await alertText(page)).includes("complete invite code"), "an incomplete code is not explained");
    await field.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    check(await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return document.activeElement.id === "invite-code" && ((s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 1) || s.boxShadow !== "none"); }),
      "the code field has no visible focus");
    await field.fill(`${WEB}/invite#code=${CODE.toLowerCase()}`);
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "You are invited" }).waitFor();
    check(await page.evaluate(() => document.activeElement?.tagName) === "H1", "focus does not move to the result");
    await look(page, "ready");

    // 2. From the working invite through sign-in and the one-time step to the profile.
    await page.getByRole("link", { name: "Join Agora" }).click();
    await page.waitForURL(/\/signin/);
    await page.goto(`${WEB}/signin?mockDoor=invite_only`, { waitUntil: "networkidle" });
    await look(page, "signin-invited");
    await devSignIn(page);
    await page.getByText("Your invite is ready.").waitFor();
    await page.getByLabel(/date of birth/i).fill("1990-03-18");
    await page.locator(".entry-age button[type=submit]").click();
    check((await alertText(page)).includes("Tick the box"), "missing terms are not explained");
    await look(page, "join-step", ".entry-panel");
    await page.getByRole("checkbox", { name: /I have read and accept the Terms/ }).check();
    await page.locator(".entry-age button[type=submit]").click();
    await page.waitForURL(/\/(onboarding|home)/);

    // 3. Signed in without a place.
    for (const [door, title] of [["invite_only", "Agora is invite-only for now."], ["paused", "Agora is not taking new members right now."], ["full", "Agora is full right now."]]) {
      page = await fresh();
      await go(page, `/signin?mockDoor=${door}`);
      await look(page, `signin-${door}`);
      await devSignIn(page);
      await page.getByRole("heading", { name: title }).waitFor();
      await page.getByRole("button", { name: "Sign out" }).waitFor();
      check(await page.getByLabel(/date of birth/i).count() === 0, `${door}: asks for a date of birth without a place`);
      await look(page, door, ".entry-panel");
    }

    // 4. A group link without an account explains itself and lets nobody past.
    page = await fresh();
    await go(page, "/signin?mockDoor=invite_only");
    await go(page, "/join/g_bayes");
    await page.waitForURL(/\/signin/);
    await page.getByText("a group link is not an invite to Agora").waitFor();
    await look(page, "group-link");

    // 5. A member is asked once for changed terms; the page behind stays usable.
    page = await fresh();
    await go(page, "/signin?mockTerms=changed");
    await devSignIn(page);
    await page.waitForURL(/\/home/);
    const notice = page.getByRole("complementary", { name: "Terms and Privacy policy" });
    await notice.waitFor();
    await look(page, "terms-changed", ".terms-notice");
    await notice.getByRole("button", { name: "I accept" }).click();
    await notice.waitFor({ state: "detached" });

    // 6. Staff.
    page = await fresh();
    await staffOn(page);
    await go(page, "/signin");
    await devSignIn(page);
    await page.waitForURL(/\/home/);
    await go(page, "/waitlist-staff");
    await page.getByRole("heading", { name: "Letting people in" }).waitFor();
    await look(page, "staff", "section[aria-labelledby^=iv-], form[aria-labelledby^=iv-]");
  } catch (e) {
    errors.push(String(e.message || e).split("\n").slice(0, 3).join(" "));
  }
  for (const c of contexts) await c.close();
  return errors;
}

if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const executablePath = process.env.AGORA_SMOKE_CHROMIUM || undefined;
const browser = await chromium.launch({ executablePath, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
for (const vp of VIEWPORTS) {
  const errors = await walk(browser, vp);
  if (errors.length) {
    failed += 1;
    console.log(`FAIL ${vp.name}: ${errors.join("; ")}`);
  } else console.log(`PASS ${vp.name}`);
}
await browser.close();
console.log(`${VIEWPORTS.length - failed}/${VIEWPORTS.length} viewports passed`);
process.exit(failed);
