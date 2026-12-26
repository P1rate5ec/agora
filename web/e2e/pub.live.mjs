// Live walk of Publishing (manuscripts, open peer review, journals, public paper page) in Chromium against the REAL API:
// every party (authors, a group member who is no author, reviewers, editors, staff, an outsider, somebody signed out),
// start to finish through the screens, plus the refusals that matter most.
// How to run (a throwaway Postgres; nothing here touches the network, archives or real accounts):
//   1. createdb walk_pub; in services/: export AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=all AGORA_FLAG_JOURNALS=1
//      AGORA_DATABASE_URL=postgresql+psycopg://...@127.0.0.1:.../walk_pub AGORA_CORS_ORIGINS=http://localhost:3111
//      AGORA_IP_RATE_LIMIT_PER_MINUTE=6000 (everybody in this walk shares one address)
//      then: alembic upgrade head; uvicorn agora.main:app --port 8111
//   2. in web/: NEXT_PUBLIC_DEV_AUTH=1 NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_API_URL=http://localhost:8111 npx next dev -p 3111
//   3. with the same AGORA_* variables: PUB_LIVE=1 node e2e/pub.live.mjs
// Env: PUB_LIVE_WEB, PUB_LIVE_API, PUB_LIVE_PY (python), PUB_LIVE_SHOTS, PUB_LIVE_TIMEOUT, PUB_LIVE_STOP=1 (end at the first failed step).
// Exits with the number of failed steps. Page errors, console errors, 5xx and 4xx no step expected are failures too.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const env = process.env;
if (env.PUB_LIVE !== "1") {
  console.log("SKIP: needs a local API, web app and database (see the top of this file)");
  process.exit(0);
}
const { chromium } = createRequire(import.meta.url)("playwright");
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const WEB = env.PUB_LIVE_WEB ?? "http://localhost:3111";
const API = env.PUB_LIVE_API ?? "http://localhost:8111";
const PY = env.PUB_LIVE_PY ?? here("../../services/.venv/bin/python");
const SHOTS = env.PUB_LIVE_SHOTS ?? "/tmp/agora-pub-live";
const PATIENCE = Number(env.PUB_LIVE_TIMEOUT ?? 30000);  // ms per action; raise it on a busy machine
const RUN = Date.now().toString(36).slice(-5);
mkdirSync(SHOTS, { recursive: true });
const helper = (...args) => JSON.parse(execFileSync(PY, [here("./pub.live.py"), ...args], {
  encoding: "utf8", cwd: here("../../services"), env: { ...env, PYTHONPATH: here("../../services") }, stdio: ["ignore", "pipe", "inherit"] }).trim().split("\n").at(-1));

// The menu asks every module whose own AGORA_FLAG_* may be off whether it is there; its 404 is the answer.
const FLAGGED_OFF = /^404 GET \/v1\/(rulebooks\/templates|grantshelf\/search|labrefs\/labs|humanhand\/categories|coopmodel\/coops\/mine|journals|folklore)/;
const results = [];
const problems = [];
const check = (c, m) => { if (!c) throw new Error(m); };
async function step(name, fn) {
  const before = problems.length;
  let why = "";
  try { await fn(); } catch (e) { why = String(e?.message ?? e).split("\n").slice(0, 4).join(" | "); }
  await new Promise((r) => setTimeout(r, 150));
  const bad = problems.slice(before);
  if (!why && bad.length) why = bad.join(" ; ");
  results.push({ name, ok: !why });
  console.log(`${why ? "FAIL" : "PASS"} ${name}${why ? `: ${why}` : ""}`);
  if (why && env.PUB_LIVE_STOP) { for (const m of members) await m.page.screenshot({ path: `${SHOTS}/STOP-${m.key}.png`, fullPage: true }).catch(() => undefined); process.exit(1); }
  if (why) for (const m of members) await m.page.screenshot({ path: `${SHOTS}/FAIL-${results.length}-${m.key}.png`, fullPage: true }).catch(() => undefined);
}

const members = [];
async function member(browser, key, who) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(PATIENCE);
  const m = { key, ...who, context, page, allowed: null };
  page.on("pageerror", (e) => problems.push(`[${key}] page error ${e.message}`));
  // Chromium also logs one console line per failed response: those are judged below, by their address.
  page.on("console", (c) => { if (c.type() === "error" && !/Failed to load resource/.test(c.text())) problems.push(`[${key}] console ${c.text().slice(0, 300)}`); });
  page.on("response", (r) => {
    if (!r.url().startsWith(API) || r.status() < 400) return;
    const line = `${r.status()} ${r.request().method()} ${r.url().slice(API.length)}`;
    if (FLAGGED_OFF.test(line)) return;
    if (!m.allowed?.test(line)) problems.push(`[${key}] ${line}`);
  });
  await fetch(`${API}/v1/profile/onboarding/finish`, { method: "POST", headers: { Authorization: `Bearer dev:${who.id}` } });
  await page.goto(`${WEB}/signin`, { timeout: 90000 });
  await page.locator("#dev-user").fill(who.id);
  await page.locator("form button[type=submit]").click();
  await page.waitForURL(/\/home/, { timeout: 60000 });
  await page.getByRole("button", { name: "I accept" }).click({ timeout: 5000 }).catch(() => undefined);  // the terms
  members.push(m);
  return m;
}
/** Runs `fn` while the given API answers (a pattern over "409 POST /v1/...") are expected refusals. */
async function refused(m, pattern, fn) {
  m.allowed = pattern;
  try { await fn(); await m.page.waitForTimeout(200); } finally { m.allowed = null; }
}
const at = (m) => new URL(m.page.url()).pathname.split("/").at(-1);
const go = async (m, path) => { await m.page.goto(`${WEB}${path}`); await m.page.locator("main h1").first().waitFor(); };
const sees = (m, text, opts = {}) => m.page.locator("main, [role=dialog]").getByText(text, opts).filter({ visible: true }).first().waitFor();
const press = (m, name, scope = m.page) => scope.getByRole("button", { name, exact: true }).filter({ visible: true }).first().click();
const field = (m, label, scope = m.page) => scope.getByLabel(label).filter({ visible: true }).first();
/** Both sizes: a screenshot of each, and nothing may stick out of a 360 px phone. */
async function look(m, name) {
  await m.page.waitForLoadState("networkidle").catch(() => undefined);
  await m.page.screenshot({ path: `${SHOTS}/${name}-1280.png`, fullPage: true });
  await m.page.setViewportSize({ width: 360, height: 780 });
  await m.page.waitForTimeout(250);
  const wide = await m.page.evaluate(() => document.documentElement.scrollWidth);
  await m.page.screenshot({ path: `${SHOTS}/${name}-360.png`, fullPage: true });
  await m.page.setViewportSize({ width: 1280, height: 900 });
  if (wide > 361) problems.push(`${name}: the page is ${wide} px wide on a 360 px phone`);
}
/** The newest notification of a member: its words, then its link followed. */
async function openNotice(m, title) {
  await go(m, "/notifications");
  await m.page.locator("main").getByRole("link", { name: title }).first().click();
  await m.page.waitForURL(/\/publishing\//);
  await m.page.locator("main h1").first().waitFor();
}


/** A kit Select: a combobox button that opens a list. */
async function choose(m, label, option) {
  await m.page.getByRole("combobox", { name: label }).filter({ visible: true }).first().click();
  await m.page.getByRole("option", { name: option }).first().click();
}
const region = (m, name) => m.page.getByRole("region", { name, exact: true });
const yes = async (m, first, second) => { await press(m, first); await press(m, second); };
const tab = (m, name) => m.page.getByRole("tab", { name, exact: true }).click();
const hidden = async (m, name) => check(await m.page.getByRole("button", { name, exact: true }).filter({ visible: true }).count() === 0, `${m.key} is offered "${name}"`);
const never = async (m, ...words) => { const t = await m.page.locator("body").innerText(); for (const w of words) check(!t.includes(w), `${m.key} can read "${w}"`); };
const api = async (m, method, path, body) => {
  const r = await fetch(`${API}/v1/publishing${path}`, { method, headers: { Authorization: `Bearer dev:${m.id}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, body: await r.json().catch(() => null) };
};

const hash = (t) => { let h = 2166136261; for (const c of t) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0; return (h ^ (h >>> 15)) >>> 0; };
/** Text nobody wrote before (earlier walks posted theirs in the same database). */
const fresh = [...Array(90)].map((_, i) => `site${hash(`${RUN}${i}`).toString(36)}`).join(" ");
/** A small PNG with a pattern made from `seed`. */
function png(seed) {
  const W = 96, crcT = [...Array(256)].map((_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (b) => { let c = 0xffffffff; for (const x of b) c = crcT[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (t, d) => { const o = Buffer.alloc(12 + d.length); o.writeUInt32BE(d.length); o.write(t, 4); d.copy(o, 8); o.writeUInt32BE(crc(o.subarray(4, 8 + d.length)), 8 + d.length); return o; };
  const raw = Buffer.alloc(W * (W + 1));
  for (let y = 0; y < W; y++) for (let x = 0; x < W; x++) raw[y * (W + 1) + 1 + x] = hash(`${seed}/${x >> 4}/${y >> 4}`) % 256;
  const head = Buffer.alloc(13); head.writeUInt32BE(W); head.writeUInt32BE(W, 4); head[8] = 8;
  return Buffer.concat([Buffer.from("89504e470d0a1a0a", "hex"), chunk("IHDR", head), chunk("IDAT", deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}

const T1 = `# Tides and small boats

## Question

How much does a spring tide change the time a small boat needs to cross the **inner bay**?

## Method

1. We timed forty crossings in calm weather with the same boat and the same crew at ${fresh}.
2. We compared the times with the tide table.

## Result

Crossing against a spring tide takes 21 minutes longer than at slack water, and with the tide 9 minutes less.`;
const T2 = `${T1}\n\n## Limits\n\nOnly one bay and one boat.`;
const T3 = `${T2}\n\nA second boat gave the same result within two minutes.`;
const TITLE = `Tides and small boats ${RUN}`, SECRET = `Hidden boat study ${RUN}`;
const JOURNAL = `Bay Letters ${RUN}`;

const s = helper("seed", RUN);
const P = s.people;
const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });
const who = {};
for (const k of Object.keys(P)) who[k] = await member(browser, k, P[k]);
const { ada, alan, mere, eve, rita, ron, chief, handler, board, out, admin } = who;
const visitor = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
visitor.on("pageerror", (e) => problems.push(`[visitor] page error ${e.message}`));
let mid = "", sid = "", jid = "";
const ms = (t = "") => `/publishing/${mid}${t && `?tab=${t}`}`;

async function newManuscript(m, title, group) {
  await go(m, "/publishing");
  await press(m, "New manuscript");
  await field(m, "Working title").fill(title);
  if (group) await choose(m, "Group", group);
  await press(m, "Create", m.page.getByRole("dialog"));
  await m.page.waitForURL(/\/publishing\/[^/?]+$/);
  return at(m);
}
async function writeText(m, words, note = "") {
  await tab(m, "Text");
  await m.page.locator("#pub-text").fill(words);
  if (note) await field(m, "What changed (optional)").fill(note);
}
async function agree(m, n) {
  await go(m, ms());
  await press(m, `I agree with version ${n}`);
  await m.page.getByRole("group", { name: "Confirm your authorship" }).waitFor({ state: "detached" });
}
async function post(m, n) {
  await go(m, ms());
  await sees(m, `Where to post version ${n}`);
  await m.page.getByRole("radio", { name: /Zenodo/ }).check();
  await m.page.getByRole("form", { name: "Post in public" }).getByRole("checkbox", { name: /tell my followers/ }).uncheck();
  await yes(m, "Post it in public", "Yes, post it");
  await m.page.getByRole("form", { name: "Post in public" }).waitFor({ state: "detached" });
}
async function publicPaper(size = 1280) {
  await visitor.setViewportSize({ width: size, height: 860 });
  const r = await visitor.goto(`${WEB}/paper/${mid}?r=${Math.random()}`);
  return { status: r.status(), text: await visitor.locator("body").innerText() };
}

// ---- writing --------------------------------------------------------------------------------------------------------------
await step("another lab keeps an unposted manuscript with the same text and figure", async () => {
  await newManuscript(eve, SECRET);
  await writeText(eve, T1);
  await press(eve, "Save as a new version");
  await sees(eve, "Version 1 (newest)");
  await tab(eve, "Checks");
  await eve.page.locator("#c-fig").setInputFiles({ name: "hidden-figure.png", mimeType: "image/png", buffer: png(RUN) });
  await sees(eve, "hidden-figure.png");
});
await step("Ada starts a manuscript, writes, reloads without losing text, saves", async () => {
  await go(ada, "/publishing");
  await sees(ada, "No manuscripts yet");
  await look(ada, "empty-list");
  mid = await newManuscript(ada, TITLE);
  await sees(ada, "Before the authors can confirm it, write the text, add a short abstract, list the authors");
  await writeText(ada, T1, "First text");
  await ada.page.waitForTimeout(300);
  ada.page.once("dialog", (d) => d.accept());
  await ada.page.reload();
  await sees(ada, "Your unsaved text from earlier is back");
  await field(ada, "What changed (optional)").fill("First text");
  await press(ada, "Save as a new version");
  await sees(ada, "Version 1 (newest)");
  await look(ada, "write");
});
await step("Ada adds the details and lists the authors with their roles", async () => {
  await press(ada, "Add the abstract");
  await field(ada, "Abstract").fill("Spring tides add 21 minutes to a crossing of the inner bay.");
  await field(ada, "Keywords").fill("tides, boats");
  await field(ada, "Funding").fill("Harbour fund 12");
  await field(ada, "References").fill("Moon L. (2020) Tide tables. doi:10.1234/tide.1\nMoon L. (2020) Tide tables. doi:10.1234/tide.1");
  await press(ada, "Save details");
  await press(ada, "List the authors");
  await press(ada, "Add authors");
  for (const p of [P.ada, P.alan]) await choose(ada, "Add someone from the group", p.name);
  await ada.page.getByText(/What they did/).first().click();
  await ada.page.getByRole("checkbox", { name: "Methodology" }).first().check();
  await look(ada, "authors-edit");
  await press(ada, "Save the list");
  await sees(ada, `2. ${P.alan.name}`);
  await sees(ada, "Your group is writing. When the text is final, ask every author to confirm it.");
});
await step("the checks find the repeated reference and say nothing about the other lab's work", async () => {
  await tab(ada, "Checks");
  await ada.page.locator("#c-fig").setInputFiles({ name: "boats.png", mimeType: "image/png", buffer: png(RUN) });
  await sees(ada, "boats.png");
  await sees(ada, "Reference 2 repeats reference 1");
  await sees(ada, "1 figure checked, none repeated.");
  await sees(ada, "Same text elsewhere");
  await never(ada, SECRET, "hidden-figure", "another group");
  await look(ada, "checks");
  await tab(ada, "Details");
  await field(ada, "References").fill("Moon L. (2020) Tide tables. doi:10.1234/tide.1");
  await press(ada, "Save details");
});
await step("a stranger cannot open it", async () => {
  await refused(out, /^404 GET .*\/publishing\/manuscripts\//, async () => {
    await out.page.goto(`${WEB}${ms()}`);
    await out.page.getByText(/not found|not here|cannot open|can't open|not in|not yours|does not exist|only/i).filter({ visible: true }).first().waitFor();
    await never(out, TITLE);
    await look(out, "stranger");
  });
  check((await publicPaper()).status === 404, "an unposted manuscript has a public page");
});

// ---- agreeing and posting --------------------------------------------------------------------------------------------------
await step("every author is asked; a member who is no author can neither agree nor post", async () => {
  await go(ada, ms());
  await press(ada, "Text is final: ask the authors");
  await sees(ada, "You are listed as an author.");
  await look(ada, "confirm");
  await go(mere, ms());
  await sees(mere, `Waiting for ${P.ada.name} and ${P.alan.name} to confirm`);
  await hidden(mere, "I agree with version 1");
  await hidden(mere, "Post it in public");
  await openNotice(alan, "Please confirm a manuscript");
  await sees(alan, "You are listed as an author.");
});
await step("a yes does not count for a title changed behind the author's back", async () => {
  await go(mere, ms("details"));
  await field(mere, "Title").fill(`${TITLE} (swapped)`);
  await press(mere, "Save details");
  await press(mere, "Text is final: ask the authors");
  await sees(mere, "Waiting for");
  await refused(alan, /^409 POST .*\/authors\/confirm/, async () => {
    await press(alan, "I agree with version 1");
    await sees(alan, /changed since you opened it/i);
    await look(alan, "confirm-stale");
  });
  await go(mere, ms("details"));
  await field(mere, "Title").fill(TITLE);
  await press(mere, "Save details");
  await press(mere, "Text is final: ask the authors");
  await sees(mere, "Waiting for");
});
await step("nothing can be posted before everybody agreed", async () => {
  await agree(ada, 1);
  await sees(ada, `Waiting for ${P.alan.name} to confirm`);
  await hidden(ada, "Post it in public");
  check((await api(ada, "POST", `/manuscripts/${mid}/preprint`, { target: "zenodo" })).status === 403, "posted without Alan");
  await agree(alan, 1);
  await sees(alan, "Every author has confirmed.");
  await go(mere, ms());
  await hidden(mere, "Post it in public");
  check((await api(mere, "POST", `/manuscripts/${mid}/preprint`, { target: "zenodo" })).status === 403, "a member who is no author posted");
});
await step("files prepared for arXiv expire when the details change", async () => {
  await go(ada, ms());
  await ada.page.getByRole("radio", { name: /arXiv/ }).check();
  await press(ada, "Prepare the files for arXiv");
  await sees(ada, "Post it on arXiv");
  await look(ada, "package");
  const [file] = await Promise.all([ada.page.waitForEvent("download"), press(ada, "Download the text")]);
  check(/\.md$/.test(file.suggestedFilename()), `file name ${file.suggestedFilename()}`);
  await go(mere, ms("details"));
  await sees(mere, "files prepared for another archive have to be prepared again");
  await field(mere, "Keywords").fill("tides, small boats");
  await press(mere, "Save details");
  await sees(mere, "Your group is writing.");
  await refused(ada, /^409 POST .*\/deposits\/.*\/confirm/, async () => {
    await ada.page.getByRole("textbox", { name: "arXiv identifier" }).fill("2612.01234");
    await press(ada, "It is posted");
    await sees(ada, /out of date/i);
  });
  check((await publicPaper()).status === 404, "unapproved details became public");
  await go(ada, ms());
  await press(ada, "Text is final: ask the authors");
  await agree(ada, 1);
  await agree(alan, 1);
});
await step("Ada posts it and everybody can read it without signing in", async () => {
  await look(ada, "post");
  await post(ada, 1);
  await sees(ada, "It is public. Next, invite people to review it in the open.");
  await look(ada, "posted");
  const p = await publicPaper(360);
  check(p.status === 200 && p.text.includes(TITLE) && p.text.includes("Crossing against a spring tide") && p.text.includes("leads nowhere"), "the public page is not right");
  check(await visitor.evaluate(() => document.documentElement.scrollWidth) <= 361, "the public page is too wide for a phone");
  await visitor.screenshot({ path: `${SHOTS}/paper-360.png`, fullPage: true });
  await openNotice(alan, "Your preprint is posted");
  await sees(alan, "It is public.");
});

// ---- review ----------------------------------------------------------------------------------------------------------------
async function inviteByName(m, p, why) {
  await go(m, ms("reviews"));
  if (why) await field(m, "Why them? (optional, sent with the invitation)").fill(why);
  await field(m, "Someone else").fill(p.name);
  await m.page.getByRole("list", { name: "People found" }).getByRole("button", { name: `Invite ${p.name}`, exact: true }).click();
  await region(m, "People you invited").getByText(p.name).waitFor();
}
async function fillReview(m, summary, overall) {
  await field(m, "Summary").fill(summary);
  await m.page.getByRole("radio", { name: overall }).check();
}
await step("Alan invites two reviewers by name", async () => {
  await go(alan, ms("reviews"));
  await look(alan, "invite");
  await inviteByName(alan, P.rita, "You know tide tables.");
  await inviteByName(alan, P.ron);
  await sees(alan, "Round 1: 0 of 2 reviews are in.");
  await look(alan, "invited");
});
await step("Rita accepts, her draft survives a reload, and she signs her review", async () => {
  await openNotice(rita, "Invitation to review a preprint");
  await sees(rita, "You know tide tables.");
  await look(rita, "invitation");
  await press(rita, "Yes, I will review it");
  await fillReview(rita, "Clear and useful. The main claim holds.", /small|minor/i);
  await sees(rita, "Draft saved");
  await rita.page.reload();
  await rita.page.waitForFunction(() => document.querySelector("#rv-summary")?.value.startsWith("Clear and useful"));
  await look(rita, "write-review");
  await yes(rita, "Send the review", "Send it");
  await sees(rita, "Your review is with the authors.");
});
await step("Ron reviews anonymously and no author screen names him as the writer", async () => {
  await openNotice(ron, "Invitation to review a preprint");
  await ron.page.getByRole("radio", { name: /Stay anonymous/ }).check();
  await press(ron, "Yes, I will review it");
  await sees(ron, "You are anonymous in this review.");
  await never(ron, "Clear and useful.");  // not before the round is over
  await fillReview(ron, "One bay is not enough for this claim.", /large|major/i);
  await sees(ron, "Draft saved");
  await yes(ron, "Send the review", "Send it");
  await sees(ron, "Your review is with the authors.");
  await go(ada, ms("reviews"));
  await sees(ada, "Reviewer 2");
  await never(ada, P.ron.name);
  const raw = JSON.stringify([(await api(ada, "GET", `/manuscripts/${mid}/reviews`)).body, (await api(alan, "GET", `/manuscripts/${mid}/reviews`)).body]);
  check(!raw.includes(P.ron.id) && !raw.includes(P.ron.name), "the review list names the anonymous reviewer");
  check(!(await publicPaper()).text.includes("One bay is not enough"), "a review is public before the round is over");
});
await step("Ada answers and closes the round; reviews and answers are public, the alias stays", async () => {
  await press(ada, `Answer Reviewer 2`);
  await field(ada, "Your answer").fill("We agree and add a section on limits.");
  await press(ada, "Send the answer");
  await sees(ada, "We agree and add a section on limits.");
  await yes(ada, "Close this round", "Close the round");
  await sees(ada, "The reviews are in.");
  await look(ada, "reviews");
  await openNotice(ron, "The authors answered your review");
  await sees(ron, "We agree and add a section on limits.");
});

// ---- the journal -----------------------------------------------------------------------------------------------------------
await step("staff set up a journal and invite its board by name", async () => {
  await go(admin, "/feature-queues");
  await tab(admin, "Journals").catch(() => undefined);
  await press(admin, "New journal");
  await field(admin, "Name").fill(JOURNAL);
  await admin.page.getByRole("dialog").getByLabel("Field", { exact: true }).fill("Oceanography");
  await press(admin, "Create", admin.page.getByRole("dialog"));
  await admin.page.getByRole("link", { name: JOURNAL }).click();
  await admin.page.waitForURL(/\/journals\/[^/]+$/);
  jid = at(admin);
  await tab(admin, "Board");
  for (const [p, role] of [[P.chief, "Editor in chief"], [P.handler, "Handling editor"], [P.board, "Board member"]]) {
    await choose(admin, "Role", role);
    await field(admin, "Person").fill(p.name);
    await press(admin, `Ask ${p.name}`);
    await region(admin, "Editorial board").getByText(p.name).waitFor();
  }
  await look(admin, "journal-setup");
});
await step("the board says yes, the chief writes the rules, staff open it", async () => {
  for (const m of [chief, handler, board]) {
    await openNotice(m, "Invitation to an editorial board");
    await press(m, "Yes, I will serve");
    await sees(m, "you are");
  }
  await tab(chief, "Rules");
  for (const [label, text] of [["About", "Short notes about bays."], ...["Peer review", "Use of AI", "Conflicts of interest", "Corrections", "Ethics"].map((x) => [x, "Written and agreed by the board."])]) {
    const b = chief.page.getByRole("button", { name: new RegExp(`^(Write it|Edit)\\s*: .*${label}`) }).first();
    await b.click();
    await chief.page.locator("#jr-text").fill(text);
    await press(chief, "Save");
    await chief.page.locator("#jr-text").waitFor({ state: "detached" });
  }
  await look(chief, "journal-rules");
  await go(admin, `/publishing/journals/${jid}`);
  await field(admin, "ISSN").fill("2049-3631");
  await refused(admin, /^400 POST .*\/activate/, async () => { await press(admin, "Open the journal"); await sees(admin, /typing mistake/); });
  let d = 0; const base = String(1000000 + Math.floor(Math.random() * 8999999));
  for (let i = 0; i < 7; i++) d += Number(base[i]) * (8 - i);
  const c = (11 - (d % 11)) % 11;
  await field(admin, "ISSN").fill(`${base.slice(0, 4)}-${base.slice(4)}${c === 10 ? "X" : c}`);
  await press(admin, "Open the journal");
  await region(admin, "Before it can open").waitFor({ state: "detached" });
});
await step("Ada sends the reviewed paper; the editors read it with a report that keeps the other lab's secret", async () => {
  await go(ada, ms("journal"));
  await choose(ada, "Journal", JOURNAL);
  await look(ada, "send-journal");
  await press(ada, "Send it");
  await sees(ada, "The editors are reading it.");
  await openNotice(handler, "A new paper to consider");
  await sees(handler, "Read the paper, its reviews and the checks, then decide.");
  sid = at(handler);
  await never(handler, SECRET, "hidden-figure", "unposted", "another group", P.ron.name);
  const desk = JSON.stringify((await api(handler, "GET", `/journals/${jid}/submissions/${sid}`)).body);
  check(!desk.includes(P.ron.id) && !desk.includes(SECRET) && !desk.includes(P.eve.id), "the desk leaks");
  await look(handler, "desk");
  await refused(ada, /^403 GET .*\/submissions\//, async () => {
    await ada.page.goto(`${WEB}/publishing/journals/${jid}/papers/${sid}`);
    await sees(ada, "This page is only for the journal's board.");
  });
});
await step("asked for a revision: new round, Rita looks again, Ron steps down", async () => {
  await handler.page.getByRole("radio", { name: /Ask for a revision/ }).check();
  await field(handler, "Reasons, for the authors").fill("Please add the limits of the study and check a second boat.");
  await yes(handler, "Send the decision", "Send it");
  await sees(handler, "The authors are revising.");
  await openNotice(alan, "A journal decided");
  await sees(alan, "Please add the limits of the study");
  await go(alan, ms());
  await writeText(alan, T2, "Limits added");
  await yes(alan, "Start the next round", "Start round");
  await sees(alan, "The newest version is not posted yet");
  await look(alan, "round-2");
  await openNotice(rita, "A revised preprint to review");
  await press(rita, "Yes, I will review it");
  await sees(rita, "Only one bay and one boat.");
  await fillReview(rita, "The limits are clear now.", /^accept|as it is|good/i);
  await sees(rita, "Draft saved");
  await yes(rita, "Send the review", "Send it");
  await sees(rita, "Your review is with the authors.");
  await openNotice(ron, "A revised preprint to review");
  await sees(ron, "this review stays anonymous too");
  await press(ron, "No, thank you");
  await sees(ron, "You said no to this one.");
  check(!(await publicPaper()).text.includes("Only one bay and one boat."), "the unposted revision is public");
});
await step("the revision goes back only after every author agreed and it was posted", async () => {
  await go(alan, ms());
  await yes(alan, "Close this round", "Close the round");
  await sees(alan, "The reviews are in.");
  await go(alan, ms("journal"));
  await sees(alan, "Almost there: post version 2 first.");
  await hidden(alan, "Send version 2 back");
  await look(alan, "resubmit-blocked");
  check((await api(alan, "POST", `/journals/${jid}/submissions/${sid}/resubmit`)).status === 409, "an unposted version went to the editors");
  await agree(alan, 2);
  await hidden(alan, "Post it in public");
  await agree(ada, 2);
  await post(ada, 2);
  await go(ada, ms("journal"));
  await press(ada, "Send version 2 back");
  await sees(ada, "The editors are reading it.");
});
await step("accepted, agreed by every author, published by the chief", async () => {
  await openNotice(handler, "A revised paper is back");
  await sees(handler, "version 2");
  await sees(handler, "Only one bay and one boat.");
  await handler.page.getByRole("radio", { name: /^Accept/ }).check();
  await field(handler, "Reasons, for the authors").fill("The limits are clear and the result is solid.");
  await yes(handler, "Send the decision", "Send it");
  await sees(handler, `Waiting for ${P.ada.name}, ${P.alan.name} to agree.`);
  for (const m of [ada, alan]) {
    await go(m, ms("journal"));
    await yes(m, "I agree to publish it there", "I agree");
    await m.page.getByRole("button", { name: "I agree to publish it there" }).waitFor({ state: "detached" });
  }
  await openNotice(chief, "A paper is ready to publish");
  await look(chief, "publish");
  await yes(chief, "Publish the article", "Publish");
  await sees(chief, "Published in this journal.");
  await go(out, `/publishing/journals/${jid}`);
  await out.page.getByRole("link", { name: TITLE }).waitFor();
  await look(out, "journal");
  let p = await publicPaper();
  for (let i = 0; i < 12 && !p.text.includes(`Published in ${JOURNAL}`); i++) { await visitor.waitForTimeout(5000); p = await publicPaper(); }  // kept for 30 s
  check(p.text.includes(`Published in ${JOURNAL}`), "the public page does not show the article");
  check(p.text.includes("Only one bay and one boat.") && p.text.includes("One bay is not enough") && p.text.includes("Reviewer 2") && !p.text.includes(P.ron.name), "public reviews or text are not right");
  await visitor.screenshot({ path: `${SHOTS}/paper-1280.png`, fullPage: true });
  await go(ada, ms());
  await sees(ada, "This paper is published in a journal.");
  for (const b of ["Withdraw the paper", "Save as a new version", "Back to draft"]) await hidden(ada, b);
});

// ---- other ways out ----------------------------------------------------------------------------------------------------------
await step("a badge for open data, backed by a public registry record", async () => {
  const record = `Tide tables ${RUN}`;
  const r = await fetch(`${API}/v1/ipregistry/records`, { method: "POST", headers: { Authorization: `Bearer dev:${P.ada.id}`, "Content-Type": "application/json" },
    body: JSON.stringify({ kind: "dataset", title: record, sha256: hash(RUN).toString(16).padStart(64, "0"), license: "CC-BY-4.0", visibility: "public" }) });
  check(r.ok, `the registry refused the record: ${r.status} ${await r.text()}`);
  await go(ada, ms("checks"));
  await press(ada, "Add a badge");
  await choose(ada, "Registry record", record);
  await field(ada, "Where anyone can get it").fill("https://example.org/tides.csv");
  await press(ada, "Add the badge");
  await sees(ada, "The data is public and openly licensed.");
  await sees(ada, "At least one signed or anonymous review is on record here.");
  await look(ada, "badges");
});
await step("a second paper: step down, post, late version, withdraw, delete a draft", async () => {
  mid = await newManuscript(ada, `Second paper ${RUN}`);
  await writeText(ada, T3);
  await press(ada, "Save as a new version");
  await tab(ada, "Checks");
  await sees(ada, new RegExp(`about \\d+% with ${TITLE}`));  // the group's own posted paper is named
  await press(ada, "Add the abstract");
  await field(ada, "Abstract").fill("Short.");
  await press(ada, "Save details");
  await press(ada, "List the authors");
  await press(ada, "Add authors");
  for (const p of [P.ada, P.alan]) await choose(ada, "Add someone from the group", p.name);
  await press(ada, "Save the list");
  await sees(ada, `2. ${P.alan.name}`);
  await press(ada, "Text is final: ask the authors");
  await go(alan, ms("authors"));
  await yes(alan, "Take my name off", "Take me off");
  await alan.page.getByRole("button", { name: "Take my name off" }).waitFor({ state: "detached" });
  await openNotice(ada, "An author stepped down");
  await press(ada, "Text is final: ask the authors");
  await agree(ada, 1);
  await post(ada, 1);
  await writeText(ada, `${T3}\n\nOne more line.`);
  await press(ada, "Save as a new version");
  await sees(ada, "The newest version is not posted yet: waiting for you to confirm it.");
  await ada.page.getByRole("button", { name: "What changed in version 2" }).click();
  await sees(ada, "One more line.");
  await look(ada, "changes");
  check(!(await publicPaper()).text.includes("One more line."), "an unposted version is public");
  await go(ada, ms("details"));
  await field(ada, "Reason, shown in public").fill("The timing data had an error.");
  await yes(ada, "Withdraw the paper", "Withdraw it");
  await sees(ada, "The authors withdrew this paper.");
  await look(ada, "withdrawn");
  mid = await newManuscript(ada, `Throwaway ${RUN}`);
  await tab(ada, "Details");
  await yes(ada, "Delete the draft", "Delete it");
  await ada.page.waitForURL(/\/publishing$/);
  await sees(ada, TITLE);
  await never(ada, `Throwaway ${RUN}`);
  await look(ada, "list");
});
await step("an invitation nobody answered: reminder or expiry, and closing a round without reviews", async () => {
  mid = await newManuscript(eve, `Eve in public ${RUN}`);
  await writeText(eve, "# Eels\n\nEels are long.");
  await press(eve, "Save as a new version");
  await press(eve, "Add the abstract");
  await field(eve, "Abstract").fill("Short.");
  await press(eve, "Save details");
  await press(eve, "List the authors");
  await press(eve, "Add authors");
  await choose(eve, "Add someone from the group", P.eve.name);
  await press(eve, "Save the list");
  await press(eve, "Text is final: ask the authors");
  await agree(eve, 1);
  await post(eve, 1);
  await inviteByName(eve, P.out);
  const inv = (await api(out, "GET", "/invitations/mine")).body[0].id;
  helper("overdue", inv);
  helper("remind");
  await go(out, "/publishing?tab=reviews");
  await look(out, "review-inbox");
  await go(out, `/publishing/reviews/${inv}`);
  await sees(out, "This invitation ran out before you answered.");
  await go(eve, ms());
  await yes(eve, "Close this round", "Close the round");
  await sees(eve, "It is public. Next, invite people to review it in the open.");
});

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} steps passed; screenshots in ${SHOTS}`);
process.exit(failed.length);
