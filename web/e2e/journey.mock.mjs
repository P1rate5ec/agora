// Core-journey walk in MOCK mode (Kimi V1 plan phase 2 exit gate): a brand-new member goes
//   age check -> short onboarding (with a reload in the middle: progress resumes) -> visibility preview + verified
//   works import -> Discover -> connect request -> accept an incoming request (connection) -> Chats: the DM and a new
//   group with that connection -> group page with its chat link -> Home feed
// on a 390x844 phone and on a 1280x800 desktop, using only the primary navigation (never /tools).
// Mock mode = in-memory fixtures (`?mock=new` starts the new-member scenario): this proves the screens and the flow,
// nothing about the real API. Run: scripts/ci_local.sh e2e-mock (builds with NEXT_PUBLIC_API_MOCK=1), or by hand with
//   AGORA_SMOKE_WEB_URL=http://localhost:3000 NODE_PATH=<dir with playwright> node web/e2e/journey.mock.mjs
// Env as smoke.mock.mjs: AGORA_SMOKE_WEB_URL, AGORA_SMOKE_SHOTS, AGORA_SMOKE_CHROMIUM. Exit code = failed viewports.
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const SHOTS = process.env.AGORA_SMOKE_SHOTS || "";
const VIEWPORTS = [
  { name: "phone-390x844", viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
  { name: "desktop-1280x800", viewport: { width: 1280, height: 800 }, isMobile: false, hasTouch: false },
];
const T = 20000;

function check(cond, what) {
  if (!cond) throw new Error(what);
}

/** Follow a primary-navigation link (sidebar on desktop, bottom bar or drawer on the phone). */
async function nav(page, href) {
  let link = page.locator(`a[href="${href}"]:visible`).first();
  if ((await link.count()) === 0) {
    await page.getByRole("button", { name: "Menu" }).first().click();
    link = page.locator(`a[href="${href}"]:visible`).first();
  }
  await link.click();
  await page.waitForURL(`**${href}`, { timeout: T });
}

async function shot(page, vp, step) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/journey-${vp.name}-${step}.png`, fullPage: false });
}

async function walk(browser, vp) {
  const context = await browser.newContext({ viewport: vp.viewport, isMobile: vp.isMobile, hasTouch: vp.hasTouch });
  const page = await context.newPage();
  const errors = [];
  const visited = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 200)));
  page.on("framenavigated", (f) => { if (f === page.mainFrame()) visited.push(new URL(f.url()).pathname); });
  page.setDefaultTimeout(T);
  try {
    // 1. Sign-up age check (field and button names are fixed: other e2e walks depend on them).
    await page.goto(`${WEB}/signin?mock=new`, { waitUntil: "networkidle" });
    await page.getByLabel("Date of birth").fill("1995-04-02");
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.waitForURL("**/onboarding");

    // 2. Onboarding part 1, then a reload: the saved part is kept and the flow resumes at part 2.
    await page.getByRole("heading", { name: "About you" }).waitFor();
    await page.getByLabel("Fields").fill("Ecology");
    await page.getByLabel("Fields").press("Enter");
    await page.getByLabel("Short bio").fill("Plankton patchiness and diffusion.");
    await shot(page, vp, "1-onboarding");
    await page.getByRole("button", { name: "Save and continue" }).click();
    await page.getByRole("heading", { name: "What you are looking for" }).waitFor();
    await page.reload({ waitUntil: "networkidle" });
    await page.getByRole("heading", { name: "What you are looking for" }).waitFor();
    check(await page.getByText("Welcome back").isVisible(), "no resume notice after reload");

    // 3. Part 2, then part 3: preview of what others see, verified import, finish.
    await page.getByLabel("collaborator").check();
    await page.getByRole("button", { name: "Save and continue" }).click();
    await page.getByRole("heading", { name: "Privacy and papers" }).waitFor();
    // The who-sees-what preview is a compact list: one row per kind of viewer.
    await page.getByRole("listitem", { name: "Any member", exact: true }).waitFor();
    await page.getByRole("listitem", { name: "A connection", exact: true }).waitFor();
    await page.getByRole("button", { name: "Import verified works" }).click();
    await page.getByText("Works imported: 1.").waitFor();
    await shot(page, vp, "2-preview");
    await page.getByRole("button", { name: "Finish", exact: true }).click();
    await page.waitForURL("**/discover");

    // 4. Discovery -> connect request.
    // Lin Haoran is this week's Collision card (not repeated in the queue), so connect with a queue suggestion.
    // Phones show the queue as a card stack: switch to the list to reach any card.
    await page.getByRole("heading", { name: "Suggestions" }).waitFor();
    await page.getByRole("article").first().waitFor();
    const asList = page.getByRole("button", { name: "Show as list" });
    if (await asList.isVisible()) await asList.click();
    const card = page.getByRole("article").filter({ hasText: "Kwame Mensah" })
      .filter({ has: page.getByRole("button", { name: "Connect", exact: true }) }).first();
    await card.getByRole("button", { name: "Connect", exact: true }).click();
    const connect = page.getByRole("dialog", { name: "Connect with Kwame Mensah" });
    await connect.getByLabel("Short note").fill("Your extremes data could test my bloom-front model.");
    await connect.getByRole("button", { name: "Send request" }).click();
    await page.getByText("Request sent to Kwame Mensah.").first().waitFor();
    await shot(page, vp, "3-discover");

    // 5. Requests: accept the incoming one -> a connection.
    await nav(page, "/requests");
    const req = page.getByRole("article").filter({ hasText: "Sofía Ramírez" }).first();
    await req.getByRole("button", { name: "Accept", exact: true }).click();
    await page.getByText("A private chat with starter questions is open in Chats.").waitFor();

    // 6. Chats: the DM with the new connection, and a group with her.
    await nav(page, "/chats");
    // A new connection without messages yet is listed under the Direct tab.
    await page.getByRole("tab", { name: /^Direct/ }).click();
    await page.getByRole("link", { name: /Message\s+Sofía Ramírez/ }).waitFor();
    await page.getByRole("button", { name: "New group" }).click();
    // The new-group sheet is stepped: about, people, then (when assistants are on) the AI policy.
    const sheet = page.getByRole("dialog", { name: "New group" });
    await sheet.getByLabel("Group name", { exact: true }).fill("Sparse counts and blooms");
    await sheet.getByRole("button", { name: "Next" }).click();
    await sheet.getByLabel("Sofía Ramírez").check();
    for (let k = 0; k < 3 && !(await sheet.getByRole("button", { name: "Create group" }).isVisible()); k += 1) {
      await sheet.getByRole("button", { name: "Next" }).click();
    }
    await sheet.getByRole("button", { name: "Create group" }).click();
    // Creating a group opens its page.
    await page.waitForURL("**/chats/g_*");
    await page.getByRole("heading", { name: "Sparse counts and blooms" }).waitFor();
    await page.getByRole("heading", { name: "Members", exact: true }).waitFor();
    check(await page.getByText("Sofía Ramírez").first().isVisible(), "new group does not list the connection");
    // One "Open chat" action: a link to the chat once it is set up, a disabled button while it is being set up.
    const openChat = page.getByRole("link", { name: /^Open chat/ }).or(page.getByRole("button", { name: "Open chat" }));
    check(await openChat.first().isVisible(), "no Open chat action on the group");
    // ...and the inbox lists it under Groups.
    await nav(page, "/chats");
    await page.getByRole("tab", { name: /^Groups/ }).click();
    await page.getByRole("link", { name: /^Open (group|chat): Sparse counts and blooms/ }).first().waitFor();
    await shot(page, vp, "4-chats");

    // 7. Feed.
    await nav(page, "/home");
    await page.locator("main").waitFor();
    await page.waitForLoadState("networkidle");
    await shot(page, vp, "5-home");

    const body = await page.locator("body").innerText();
    check(!/Application error|Unhandled Runtime Error/.test(body), "error overlay text on Home");
    check(!visited.some((p) => p.startsWith("/tools")), `entered Tools: ${visited.join(" ")}`);
    if (errors.length) throw new Error(`page errors: ${errors.join("; ")}`);
    console.log(`PASS ${vp.name}: ${[...new Set(visited)].join(" -> ")}`);
    return true;
  } catch (e) {
    await shot(page, vp, "FAILED").catch(() => undefined);
    console.log(`FAIL ${vp.name}: ${String(e.message || e).split("\n")[0]} (at ${page.url()})`);
    return false;
  } finally {
    await context.close();
  }
}

if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const executablePath = process.env.AGORA_SMOKE_CHROMIUM || undefined;
const browser = await chromium.launch({ executablePath, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
let failed = 0;
for (const vp of VIEWPORTS) if (!(await walk(browser, vp))) failed += 1;
await browser.close();
console.log(`${VIEWPORTS.length - failed}/${VIEWPORTS.length} viewports completed the core journey`);
process.exit(failed);
