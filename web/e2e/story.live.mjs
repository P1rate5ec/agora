// Live walk of the three story features (Blind Spot Report, The Making Of, Folklore File) in Chromium against the
// REAL API on Postgres, by every person who takes part. Only the language model, the literature search and the feed
// are stand-ins; `story-live-server.py` scripts them and makes the people. Not part of `npm test`.
//
//   1. an empty Postgres database named walk_story:  cd services && alembic upgrade head
//   2. AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=all AGORA_FLAG_FOLKLORE=1 AGORA_DATABASE_URL=...
//      AGORA_CORS_ORIGINS=http://localhost:3115 PYTHONPATH=$PWD .venv/bin/python ../web/e2e/story-live-server.py --port 8115
//   3. cd web && NEXT_PUBLIC_DEV_AUTH=1 NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_API_URL=http://localhost:8115 npx next dev -p 3115
//   4. AGORA_LIVE_WEB_URL=http://localhost:3115 AGORA_LIVE_API_URL=http://localhost:8115 node e2e/story.live.mjs
//
// AGORA_LIVE_WEB_SHOTS: where screenshots go (360 and 1280 px wide). A page error, a console error, a 5xx, or a 4xx
// that the step did not announce fails the step. The exit code is the number of failed steps.
// AGORA_STORY_ONLY=rosetta|makingof|folklore walks one of them (scripts/feature_alone.sh).
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";

const env = process.env;
const [WEB, API] = [env.AGORA_LIVE_WEB_URL, env.AGORA_LIVE_API_URL];
const SHOTS = env.AGORA_LIVE_WEB_SHOTS || "/tmp/agora-story";
if (!(WEB && API)) {
  console.log("SKIP: needs AGORA_LIVE_WEB_URL and AGORA_LIVE_API_URL (see the header)");
  process.exit(0);
}
const { chromium } = createRequire(import.meta.url)("playwright");
mkdirSync(SHOTS, { recursive: true });
const WAIT = { timeout: Number(env.AGORA_LIVE_WAIT_MS || 60000) };

const check = (ok, why) => { if (!ok) throw new Error(why); };
const walk = async (path, body) => {
  const r = await fetch(`${API}/walk/${path}`, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  check(r.ok, `walk/${path} answered ${r.status}`);
  return r.json();
};
const ids = await walk("seed", {});
const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });

let failed = 0, passed = 0;
let trouble = [];
// The app shell asks modules behind a server flag whether they are open; "closed" is a 404 and not a fault here.
const SHELL = /^404 GET \/v1\/(rulebooks\/templates|grantshelf\/search|labrefs\/labs|humanhand\/categories|coopmodel\/coops\/mine)$/;
let allowed = [];  // refusals the current step provokes on purpose: "403 POST /v1/..." patterns
const people = {};

async function as(key, roles = "") {
  if (people[key]?.page) return people[key].page;
  const context = await browser.newContext({ viewport: { width: 1280, height: 860 } });
  const page = await context.newPage();
  page.setDefaultTimeout(WAIT.timeout);
  page.on("pageerror", (e) => trouble.push(`[${key}] page error: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) trouble.push(`[${key}] console: ${m.text().slice(0, 300)}`); });
  page.on("response", (r) => {
    if (!r.url().startsWith(API) || r.status() < 400) return;
    const line = `${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`;
    if (!SHELL.test(line) && !allowed.some((a) => a.test(line))) trouble.push(`[${key}] ${line}`);
  });
  people[key] = { page, context, token: `dev:${ids[key]}${roles ? `:${roles}` : ""}` };
  await page.goto(`${WEB}/signin`);
  await page.getByLabel(/user/i).first().fill(`${ids[key]}${roles ? `:${roles}` : ""}`);
  await page.locator("form button[type=submit]").click();
  await page.waitForURL((u) => u.pathname === "/home", WAIT);
  return page;
}
/** Closes someone's browser (fifteen open ones are too much for a small machine); `as` signs them in again. */
async function leaves(key) {
  await people[key].context.close();
  people[key].page = people[key].context = null;
}
async function api(key, method, path, body) {
  const r = await fetch(`${API}/v1${path}`, { method, headers: { Authorization: `Bearer ${people[key].token}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, body: await r.json().catch(() => null) };
}
// scripts/feature_alone.sh: The Making Of without papers, ledger and AI has the group's own record and dead ends only.
const BARE = env.AGORA_ALONE === "1" && !(env.AGORA_FEATURES_ENABLED ?? "").split(",").includes("publishing");
const BARE_STEPS = /bea offers a private|nothing but its own start|only the group's own record/;
const ONLY = env.AGORA_STORY_ONLY;  // rosetta, makingof or folklore: walk one of the three
async function step(name, fn, expect = []) {
  if (ONLY && !name.startsWith(`${ONLY}:`)) return;
  if (name.startsWith("makingof:") && (BARE ? !BARE_STEPS.test(name) : /only the group's own record/.test(name))) return;
  trouble = [];
  allowed = expect;
  try {
    await fn();
    await new Promise((r) => setTimeout(r, 200));
    check(trouble.length === 0, [...new Set(trouble)].join(" | "));
    passed += 1;
    console.log(`PASS ${name}`);
  } catch (e) {
    failed += 1;
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 4).join(" | ")}${trouble.length ? ` || ${[...new Set(trouble)].join(" | ")}` : ""}`);
    for (const [k, p] of Object.entries(people)) await p.page?.screenshot({ path: `${SHOTS}/FAIL-${failed}-${k}.png` }).catch(() => undefined);
  }
}
/** Screenshots at both widths; nothing may stick out of a 360 px phone. */
async function look(page, name) {
  for (const [w, h] of [[1280, 860], [360, 780]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForLoadState("networkidle", { timeout: 8000 }).catch(() => undefined);
    await page.waitForTimeout(250);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    await page.screenshot({ path: `${SHOTS}/${name}-${w}.png`, fullPage: true });
    check(wide <= w + 1, `${name} is ${wide}px wide on a ${w}px screen`);
  }
  await page.setViewportSize({ width: 1280, height: 860 });
}
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const said = (page, text) => page.getByRole("status").filter({ hasText: text }).first().waitFor(WAIT);
async function choose(page, selector, label) {
  const c = page.locator(selector);
  await c.click();
  await page.locator(`[id="${await c.getAttribute("aria-controls")}"]`).getByRole("option", { name: label, exact: true }).click();
}
async function open(page, path, heading) {
  await page.goto(`${WEB}${path}`);
  await page.getByRole("heading", { level: 1, name: heading }).first().waitFor({ state: "attached", ...WAIT });
}
async function allowAi(page) {
  await page.goto(`${WEB}/settings/feed#ai-h`);
  await page.locator("#ai-optin").click();
  await page.locator("form#ai button[type=submit]").click();
  await page.locator("form#ai").getByRole("status").waitFor(WAIT);
}

// ------------------------------------------------------------------------------------------- Blind Spot Report
await step("rosetta: without AI features nothing is read, Home and the report say why", async () => {
  const page = await as("ada");
  const card = page.getByRole("region", { name: "Blind Spot Report" });
  await card.getByRole("link", { name: "Turn on AI features" }).waitFor();
  await open(page, "/rosetta", "Blind Spot Report");
  await page.getByRole("heading", { name: "Turn on AI features first" }).waitFor();
  await look(page, "rosetta-1-no-ai");
  const llm = await walk("llm");
  check(llm.model === 0 && llm.searches.length === 0, "something was sent before anyone agreed");
});
await step("rosetta: search not set up is said plainly", async () => {
  const page = await as("ada");
  await allowAi(page);
  await walk("mode", { search: "off" });
  await open(page, "/rosetta", "Blind Spot Report");
  await page.getByText("not set up here yet").waitFor();
  await look(page, "rosetta-2-not-set-up");
  check(await button(page, "I agree, write my report").count() === 0, "asks for agreement to a search that does not exist");
  await open(page, "/home", /./);
  await page.waitForLoadState("networkidle");
  check(await page.getByRole("region", { name: "Blind Spot Report" }).count() === 0, "Home shows a dead card");
  check((await walk("llm")).model === 0, "the model was asked although no report can be written");
});
await step("rosetta: Home asks for the search permission, and a failed search is not a result", async () => {
  await walk("mode", { search: "down" });
  const page = await as("ada");
  await open(page, "/home", /./);
  await page.getByRole("region", { name: "Blind Spot Report" }).getByRole("link", { name: "See what is sent" }).click();
  await page.getByText("sent to OpenAlex").waitFor();
  await look(page, "rosetta-3-consent");
  await button(page, "I agree, write my report").click();
  await page.getByRole("alert").filter({ hasText: "did not answer" }).waitFor(WAIT);
  await look(page, "rosetta-4-search-down");
  await page.getByText("Search queries sent (2)").waitFor();
  const before = (await walk("llm")).model;
  await open(page, "/home", /./);
  await page.waitForLoadState("networkidle");
  check((await walk("llm")).model === before, "opening Home after a failed try pays for the model again");
});
await step("rosetta: no convincing match", async () => {
  await walk("mode", { search: "none" });
  await walk("minute", {});
  const page = await as("ada");
  await open(page, "/rosetta", "Blind Spot Report");
  await button(page, "Write my report").click();
  await page.getByText("No convincing match this time").waitFor(WAIT);
  await look(page, "rosetta-5-no-match");
});
await step("rosetta: two bridges, a member and an author, no invented or own-field paper", async () => {
  await walk("mode", { search: "on" });
  await walk("minute", {});
  const page = await as("ada");
  await button(page, "Write a new report").click();
  const list = page.getByRole("list", { name: "Places to look" });
  await list.getByRole("link", { name: /Percolation thresholds/ }).waitFor(WAIT);
  check(await list.locator("> li").count() === 2, "expected two bridges");
  check((await list.getByRole("link", { name: /Percolation thresholds/ }).getAttribute("href")) === "https://doi.org/10.5555/walk.percolation", "wrong paper link");
  await list.getByText("R. Example").waitFor();
  const member = list.getByRole("link", { name: "Lee Vance" });
  check((await member.getAttribute("href")) === `/profile/${ids.lee}`, "no link to the member in that field");
  const text = await page.locator("main").innerText();
  check(!/own field|invented/i.test(text), "an own-field or invented paper is shown");
  await page.getByText(/Search queries sent/).click();
  await page.getByText("loss of connectivity when edges are removed").waitFor();
  await look(page, "rosetta-6-report");
  check(!(await walk("llm")).searches.some((q) => /quill/i.test(q)), "the member's name left Agora");
});
await step("rosetta: feedback is kept, the teaser is on Home, the member link works", async () => {
  const page = await as("ada");
  const first = page.getByRole("list", { name: "Places to look" }).locator("> li").first();
  await button(first, "Useful").click();
  await said(page, "Thanks");
  await page.reload();
  check((await button(page.getByRole("list", { name: "Places to look" }).locator("> li").first(), "Useful").getAttribute("aria-pressed")) === "true", "feedback was lost");
  await open(page, "/home", /./);
  const card = page.getByRole("region", { name: "Blind Spot Report" });
  await card.getByText(/Percolation thresholds/).waitFor();
  await look(page, "rosetta-7-home");
  await card.getByRole("link", { name: "Full report" }).click();
  await page.waitForURL(/\/rosetta$/, WAIT);
  await page.getByRole("link", { name: "Lee Vance" }).click();
  await page.getByRole("heading", { name: "Lee Vance" }).first().waitFor();
});
await step("rosetta: daily limit, stop searches, delete", async () => {
  const page = await as("ada");
  await open(page, "/rosetta", "Blind Spot Report");
  await page.getByText("1 left today").waitFor();
  await walk("minute", {});
  await button(page, "Write a new report").click();
  await page.getByText("No new report until tomorrow").waitFor(WAIT);
  check(await button(page, "Write a new report").isDisabled(), "can still ask for a fourth report");
  await button(page, "Stop sending searches").click();
  await button(page, "Stop").click();
  await page.getByRole("heading", { name: "Searches are off" }).waitFor();
  await look(page, "rosetta-8-stopped");
  await button(page, "Delete this report").click();
  await button(page, "Delete").click();
  await page.getByRole("heading", { name: "Before your first report" }).waitFor();
  check((await api("ada", "GET", "/rosetta/report")).body.items.length === 0, "the report is still there");
});
await step("rosetta: an empty profile is told what to add", async () => {
  const page = await as("newcomer");
  await allowAi(page);
  await open(page, "/rosetta", "Blind Spot Report");
  await button(page, "I agree, write my report").click();
  await page.getByRole("alert").filter({ hasText: "Add a short bio" }).waitFor(WAIT);
  await look(page, "rosetta-9-empty-profile");
  await leaves("newcomer");
});

// ---------------------------------------------------------------------------------------------- The Making Of
let story = "";
await step("makingof: bea offers a private dead end, found although the board is busy", async () => {
  const page = await as("bea");
  await open(page, "/making-of", "The Making Of");
  await choose(page, "#mo-group", "Drought Lab");
  await page.getByText("Your private items").click();
  await page.getByRole("checkbox", { name: /Dye tracing did not work/ }).click();
  await said(page, "may now mention it");
  await look(page, "makingof-1-private-items");
  check(await page.getByRole("checkbox", { name: /Dye tracing/ }).isChecked(), "the choice is not shown");
});
await step("makingof: ada drafts from the record, in plain words, with evidence", async () => {
  const page = await as("ada");
  await open(page, "/making-of", "The Making Of");
  await page.getByText("No stories yet").waitFor();
  await choose(page, "#mo-group", "Drought Lab");
  await choose(page, "#mo-paper", "Fungal networks fail suddenly under drought");
  await button(page, "Draft the story").click();
  await page.waitForURL(/\/making-of\/[^/]+$/, WAIT);
  story = page.url().split("/").pop();
  await page.getByText("Waiting for").first().waitFor();
  const text = await page.locator("main").innerText();
  check(/40 soil cores/.test(text), "bea's contribution is missing");
  check(!/group\.created|sha256|publishing\.|[0-9a-f]{12}/.test(text), `raw codes in the story: ${text.match(/group\.created|sha256|publishing\.|[0-9a-f]{12}/)?.[0]}`);
  check(!/1887|thrilled/.test(await page.locator("section[aria-labelledby=mo-words]").innerText()), "an unsupported sentence got into the story");
  await page.getByText(/Sentences the AI wrote that were left out/).click();
  await page.getByText(/1887/).waitFor();
  check(!(await walk("llm")).text.includes("Dye tracing"), "bea's private item went to the model without her AI opt-in");
  await look(page, "makingof-2-draft");
});
await step("makingof: an outsider and a member not needed", async () => {
  const page = await as("outsider");
  await page.goto(`${WEB}/making-of/${story}`);
  await page.getByText(/not found/i).first().waitFor();
  await look(page, "makingof-3-outsider");
  const cy = await as("cy");
  await open(cy, "/making-of", "The Making Of");
  await cy.getByRole("link", { name: /The making of/ }).click();
  await cy.getByRole("heading", { name: "The story" }).waitFor();
  check(await button(cy, "Approve these words").count() === 0, "someone not in the story can approve it");
}, [/404 GET \/v1\/makingof/]);
await step("makingof: ada edits, bea says no, the reason is shown", async () => {
  const page = await as("ada");
  await button(page, "Edit the words").click();
  await look(page, "makingof-4-edit");
  await page.getByLabel("Line 1", { exact: true }).fill("Ada Quill first wondered whether the network fails all at once.");
  await button(page, "Save changes").click();
  await said(page, "Saved");
  const bea = await as("bea");
  await open(bea, "/making-of", "The Making Of");
  await bea.getByText("Needs your approval").first().waitFor();
  await look(bea, "makingof-5-list");
  await bea.getByRole("link", { name: /The making of/ }).click();
  await button(bea, "Say no").click();
  await bea.getByRole("textbox", { name: "Why? (optional)" }).fill("Please say how many plots.");
  await button(bea, "Send").click();
  await said(bea, "did not approve");
  await page.reload();
  await page.getByText("Please say how many plots.").waitFor();
});
await step("makingof: approving words that changed meanwhile is refused", async () => {
  const bea = await as("bea"), page = await as("ada");
  await button(page, "Edit the words").click();
  await page.getByLabel("Line 1", { exact: true }).fill("Ada Quill first wondered whether the network fails all at once, in three plots.");
  await button(page, "Save changes").click();
  await said(page, "Saved");
  await button(bea, "Approve these words").click();
  await bea.getByRole("alert").filter({ hasText: "changed since you read it" }).waitFor();
  await bea.getByText("in three plots").first().waitFor();
}, [/409 POST .*approve/]);
await step("makingof: two people edit at once, the second does not overwrite the first", async () => {
  const bea = await as("bea"), page = await as("ada");
  await button(page, "Edit the words").click();
  await button(bea, "Edit the words").click();
  await bea.getByLabel("Title", { exact: true }).fill("How the network failed");
  await button(bea, "Save changes").click();
  await said(bea, "Saved");
  await page.getByLabel("Title", { exact: true }).fill("Ada's own title");
  await button(page, "Save changes").click();
  await page.getByRole("alert").filter({ hasText: "changed the story" }).waitFor();
  await button(page, "Save changes").click();
  await page.waitForTimeout(800);
  await page.getByRole("alert").filter({ hasText: "changed the story" }).waitFor();
  await button(page, "Cancel").click();
  await page.getByRole("heading", { level: 1, name: "How the network failed" }).waitFor();
}, [/409 PUT .*claims/]);
await step("makingof: both approve through their notification, ada publishes", async () => {
  const bea = await as("bea"), page = await as("ada");
  await bea.goto(`${WEB}/notifications`);
  await bea.getByRole("link", { name: /story that includes you/i }).first().click();
  await bea.waitForURL(new RegExp(`/making-of/${story}`), WAIT);
  await button(bea, "Approve these words").click();
  await said(bea, "Approved");
  check(await button(bea, "Publish to the feed").count() === 0, "can publish before everyone approved");
  await button(page, "Approve these words").click();
  await page.getByText("Everyone approved these exact words").waitFor();
  await page.getByText("Preview the post").click();
  await look(page, "makingof-6-approved");
  await button(page, "Publish to the feed").click();
  await button(page, "Publish").click();
  await said(page, "Published");
  const posts = (await walk("posts")).filter((p) => p.account_id === "ma-ada");
  check(posts.length > 0 && posts.some((p) => p.text.includes("How the network failed")), "nothing reached the feed");
  await look(page, "makingof-7-published");
});
await step("makingof: bea takes her private item back, the published story comes down", async () => {
  const bea = await as("bea");
  await open(bea, "/making-of", "The Making Of");
  await choose(bea, "#mo-group", "Drought Lab");
  await bea.getByText("Your private items").click();
  await bea.getByRole("checkbox", { name: /Dye tracing/ }).click();
  await said(bea, "Removed from this group");
  check((await walk("posts")).filter((p) => p.account_id === "ma-ada").length === 0, "the posts are still on the feed");
  await bea.goto(`${WEB}/making-of/${story}`);
  await bea.getByText("Taken down from the feed").waitFor();
  check(!/Dye tracing/.test(await bea.locator("main").innerText()), "the item is still in the story");
});
await step("makingof: reopen, model down gives the plain record, keep private, delete", async () => {
  const page = await as("ada");
  await page.goto(`${WEB}/making-of/${story}`);
  await button(page, "Reopen").click();
  await said(page, "Reopened");
  await walk("mode", { llm: "down" });
  await button(page, "Draft again").click();
  await page.getByRole("group", { name: /Replace the words/ }).getByRole("button", { name: "Draft again" }).click();
  await page.getByText("The AI could not write this time").waitFor(WAIT);
  await look(page, "makingof-8-plain");
  await walk("mode", { llm: "on" });
  await button(page, "Keep private").click();
  await page.getByRole("group", { name: /off the feed/ }).getByRole("button", { name: "Keep private" }).click();
  await said(page, "Kept private");
  await button(page, "Delete story").click();
  await button(page, "Delete").click();
  await page.waitForURL(/\/making-of$/, WAIT);
  await page.getByText("No stories yet").waitFor();
});
await step("makingof: only the group's own record: drafted, approved by both, published, taken down", async () => {
  const page = await as("ada");
  await open(page, "/making-of", "The Making Of");
  await choose(page, "#mo-group", "Drought Lab");
  await button(page, "Draft the story").click();
  await page.waitForURL(/\/making-of\/[^/]+$/, WAIT);
  await page.getByText(/AI features are off/).first().waitFor();
  const text = await page.locator("main").innerText();
  check(/Dye tracing/.test(text), "the item bea offered is missing");
  check(!/group\.created|sha256|[0-9a-f]{12}/.test(text), "raw codes in the story");
  await look(page, "makingof-10-own-record");
  const bea = await as("bea");
  await bea.goto(page.url());
  for (const p of [bea, page]) {
    await p.reload();
    await button(p, "Approve these words").click();
    await said(p, "Approved");
  }
  await page.getByText("Everyone approved these exact words").waitFor();
  await button(page, "Publish to the feed").click();
  await button(page, "Publish").click();
  await said(page, "Published");
});
await step("makingof: a group with nothing but its own start", async () => {
  const page = await as("ada");
  await choose(page, "#mo-group", "Empty Room");
  await button(page, "Draft the story").click();
  await page.waitForURL(/\/making-of\/[^/]+$/, WAIT);
  await look(page, "makingof-9-empty-group");
});

// --------------------------------------------------------------------------------------------- Folklore File
const RULE = "Grids glow-discharged for longer than a minute tear during blotting, whatever the manual says.";
await step("folklore: an outsider can read but not write", async () => {
  const page = await as("outsider");
  await open(page, "/folklore", "Folklore File");
  await page.getByText("No confirmed entries yet").waitFor();
  await look(page, "folklore-1-empty");
  await page.getByRole("tab", { name: "Mine" }).click();
  await page.getByText("Only verified insiders can write").waitFor();
  await page.getByLabel("Its name").fill("Cryo-electron tomography");
  await page.getByLabel("The unwritten rule").fill(RULE);
  await button(page, "Send for checking").click();
  await page.getByRole("alert").filter({ hasText: /insiders/ }).waitFor();
  await look(page, "folklore-2-outsider");
}, [/403 POST .*statements/]);
await step("folklore: the writer is stopped from naming a person, then submits", async () => {
  const page = await as("writer");
  await open(page, "/folklore?tab=mine", "Folklore File");
  await page.getByText("You can write about").waitFor();
  await page.getByLabel("Its name").fill("Cryo-electron tomography");
  await page.getByLabel("The unwritten rule").fill("Everybody knows that insider a tears every grid they touch.");
  await button(page, "Send for checking").click();
  await page.getByRole("alert").filter({ hasText: "named individuals" }).waitFor();
  await page.getByLabel("The unwritten rule").fill(RULE);
  await button(page, "Send for checking").click();
  await said(page, "asked privately");
  await page.getByText("Being checked").waitFor();
  await look(page, "folklore-3-writer");
  check((await api("writer", "GET", "/folklore/reviews")).body.length === 0, "the writer is asked about their own words");
  check(!/There are not yet enough/.test(await page.locator("main").innerText()), "says there are too few insiders");
}, [/400 POST .*statements/]);
const vote = async (key, label) => {
  const page = await as(key);
  await open(page, "/folklore?tab=review", "Folklore File");
  await page.getByRole("list", { name: "Statements to check" }).getByText(RULE).waitFor();
  if (key === "in1") await look(page, "folklore-4-review");
  await button(page, label).click();
  await said(page, "Nobody sees how you answered");
  await page.getByText("Nothing is waiting for you").waitFor();
  await leaves(key);
};
await step("folklore: a notification leads to the review inbox; four confirm, two of them wrote together", async () => {
  const page = await as("in1");
  await page.goto(`${WEB}/notifications`);
  await page.getByRole("link", { name: /is this true/i }).first().click();
  await page.waitForURL(/\/folklore/, WAIT);
  for (const k of ["in1", "in2", "in6", "in7"]) await vote(k, "This is true");
  await vote("in8", "I cannot say");
  await walk("daily", {});
  check((await api("outsider", "GET", "/folklore/entries")).body.length === 0, "visible with only three independent confirmations");
});
await step("folklore: one disputes, two more confirm; nothing shows before the daily run", async () => {
  await vote("in5", "This is not true");
  await vote("in3", "This is true");
  await vote("in4", "This is true");
  check((await api("outsider", "GET", "/folklore/entries")).body.length === 0, "a vote made the entry visible at once");
  await walk("daily", {});
  const page = await as("outsider");
  await open(page, "/folklore", "Folklore File");
  await page.getByText(RULE).waitFor();
  await page.getByText("Confirmed by 5-9 insiders").waitFor();
  await look(page, "folklore-5-visible");
  await page.getByRole("searchbox", { name: "Search", exact: true }).fill("nothing like it");
  await page.getByRole("search").getByRole("button", { name: "Search" }).click();
  await page.getByText("Nothing matches").waitFor();
});
await step("folklore: nobody can tell who wrote, confirmed or disputed", async () => {
  await as("staff", "moderator");
  const names = ["writer", ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => `in${n}`)];
  const seen = {};
  for (const who of ["outsider", "writer", "in1", "in5", "in8", "staff"]) {
    for (const path of ["/folklore/entries", "/folklore/statements/mine", "/folklore/reviews", "/notifications", ...(who === "staff" ? ["/folklore/admin/statements"] : [])]) {
      const r = await api(who, "GET", path);
      check(r.status === 200, `${who} ${path} ${r.status}`);
      const text = JSON.stringify(r.body);
      for (const n of names) check(n === who || !text.includes(ids[n]), `${path} shows ${who} the id of ${n}`);
      check(!/Insider [A-H]|Wren Insider/.test(text), `${path} shows ${who} a name`);
      check(!/confirm_count|voted_at|submitter|reviewer/.test(text), `${path} shows ${who} internal fields`);
      if (path === "/folklore/entries") seen[who] = text;
    }
  }
  check(new Set(Object.values(seen)).size === 1, "the entry looks different to people who took part");
  const id = JSON.parse(seen.outsider)[0].id;
  check((await api("in1", "POST", `/folklore/statements/${id}/withdraw`)).status === 404, "a reviewer can tell it is not a missing statement");
  const mine = (await api("writer", "GET", "/folklore/statements/mine")).body[0];
  check(mine.confirmations === "5-9" && mine.enough_insiders === null, "the writer learns more than the band");
});
await step("folklore: three reports hide it, a moderator restores it, the same three cannot hide it again", async () => {
  for (const k of ["outsider", "ada", "bea"]) {
    const page = await as(k);
    await open(page, "/folklore", "Folklore File");
    await button(page, "Report").click();
    await page.getByRole("textbox", { name: "What is wrong with it?" }).fill("Not true in our lab");
    await page.getByRole("form", { name: "What is wrong with it?" }).getByRole("button", { name: "Report" }).click();
    await said(page, "A moderator can see it");
  }
  check((await api("in1", "GET", "/folklore/entries")).body.length === 0, "still visible after three reports");
  const w = await as("writer");
  await open(w, "/folklore?tab=mine", "Folklore File");
  await w.getByText("Under review").waitFor();
  const staff = await as("staff", "moderator");
  await staff.goto(`${WEB}/feature-queues`);
  await staff.getByRole("tab", { name: "Folklore" }).click();
  const panel = staff.getByRole("list", { name: "Folklore entries" });
  await panel.getByText(RULE).waitFor(WAIT);
  await staff.getByRole("button", { name: /^Restore the entry/ }).click();
  await staff.getByRole("dialog").getByRole("button", { name: "Restore" }).click();
  await panel.waitFor({ state: "detached" });
  const page = await as("outsider");
  await page.reload();
  await page.getByText("You reported this").waitFor();
});
await step("folklore: after a year it is hidden, confirmers are asked again, and it can come back", async () => {
  await walk("age", { days: 400 });
  await walk("daily", {});
  const w = await as("writer");
  await open(w, "/folklore?tab=mine", "Folklore File");
  await w.getByText("Needs fresh confirmations").waitFor();
  const page = await as("in1");
  await open(page, "/folklore?tab=review", "Folklore File");
  await page.getByText("Is it still true?").waitFor();
  await look(page, "folklore-6-again");
  for (const k of ["in1", "in2", "in3", "in4", "in6"]) await vote(k, "This is true");
  await walk("daily", {});
  await w.reload();
  await w.getByText("Visible", { exact: true }).waitFor();
  await look(w, "folklore-7-mine");
});
await step("folklore: the writer withdraws it", async () => {
  const w = await as("writer");
  await button(w, "Withdraw").click();
  await button(w.getByRole("group", { name: /for good/ }), "Withdraw").click();
  await said(w, "Withdrawn");
  await w.getByText("You withdrew it").waitFor();
  check((await api("in1", "GET", "/folklore/entries")).body.length === 0, "still visible");
});

console.log(`\n${passed} steps passed, ${failed} failed. Screenshots: ${SHOTS}`);
await browser.close();
process.exit(failed);
