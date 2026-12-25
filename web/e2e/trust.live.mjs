// Live walk of Blind Validation and Outside Testers in Chromium against the REAL API: every party (team, lab, owner,
// tester, arbiter, outsider), start to finish through the screens, plus the refusals that matter most.
// How to run (a throwaway Postgres; nothing here touches the network, money or real accounts):
//   1. createdb walk_trust; in services/: export AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=all AGORA_PAYMENTS_ACTIVATED=1
//      AGORA_FLAG_BLINDVALIDATION=1 AGORA_FLAG_OUTSIDE_TESTERS=1 AGORA_DATABASE_URL=postgresql+psycopg://...@127.0.0.1:.../walk_trust
//      AGORA_CORS_ORIGINS=http://localhost:3114 AGORA_NEUTRALGROUND_PROVIDER=container (or fake: practice room)
//      then: alembic upgrade head; uvicorn agora.main:app --port 8114
//   2. in web/: NEXT_PUBLIC_DEV_AUTH=1 NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_API_URL=http://localhost:8114 npx next dev -p 3114
//   3. with the same AGORA_* variables: NODE_PATH=$(npm root -g) TRUST_LIVE=1 node e2e/trust.live.mjs
// Env: TRUST_LIVE_WEB, TRUST_LIVE_API, TRUST_LIVE_PY (python), TRUST_LIVE_SHOTS, TRUST_LIVE_ONLY=bv|ot, TRUST_LIVE_TIMEOUT (ms, for a slow
// machine). What the API can
// do (payments on or off, real or practice room) is read from its options, and the walk follows it.
// Exits with the number of failed steps. Page errors, console errors, 5xx and 4xx no step expected are failures too.
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const env = process.env;
if (env.TRUST_LIVE !== "1") {
  console.log("SKIP: needs a local API, web app and database (see the top of this file)");
  process.exit(0);
}
const { chromium } = createRequire(import.meta.url)("playwright");
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const WEB = env.TRUST_LIVE_WEB ?? "http://localhost:3114";
const API = env.TRUST_LIVE_API ?? "http://localhost:8114";
const PY = env.TRUST_LIVE_PY ?? here("../../services/.venv/bin/python");
const SHOTS = env.TRUST_LIVE_SHOTS ?? "/tmp/agora-trust-live";
const TIMEOUT = Number(env.TRUST_LIVE_TIMEOUT ?? 15000);
const ONLY = env.TRUST_LIVE_ONLY ?? "";
const RUN = Date.now().toString(36).slice(-5);
mkdirSync(SHOTS, { recursive: true });
const helper = (...args) => JSON.parse(execFileSync(PY, [here("./trust.live.py"), ...args], {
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
  if (why) for (const m of members) await m.page.screenshot({ path: `${SHOTS}/FAIL-${results.length}-${m.key}.png`, fullPage: true }).catch(() => undefined);
}

const members = [];
async function member(browser, key, who) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(TIMEOUT);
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
  await page.goto(`${WEB}/signin`);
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
const tick = async (form) => { await form.getByRole("checkbox").first().waitFor(); for (const c of await form.getByRole("checkbox").all()) await c.check(); };
const form = (m, name) => m.page.getByRole("form", { name, exact: true });
const text = (m) => m.page.locator("main").innerText();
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
  const item = m.page.locator("main").getByText(title).first();
  await item.waitFor();
  await item.click({ force: true });  // the whole row is one link, laid over its words
}

// ---- Blind Validation -------------------------------------------------------------------------------------------------
async function newStudy(m, title, { price, unpaidOnly } = {}) {
  await go(m, "/blind-validation");
  await m.page.getByRole("button", { name: "New study", exact: true }).first().click();
  const f = form(m, "New study");
  await field(m, "Question", f).fill(title);
  await field(m, "Field (optional)", f).fill("Biochemistry");
  if (price) await field(m, /Price for the lab/, f).fill(price);
  if (unpaidOnly) check(await f.getByLabel(/Price for the lab/).count() === 0, "a price can be typed while payments are off");
  await tick(f);
  await press(m, "Create the study", f);
  await m.page.waitForURL(/\/blind-validation\/[^/]+$/);
  await sees(m, "Seal your prediction");
  return at(m);
}
async function invite(m, who) {
  await field(m, "Find somebody to run the study").fill(who.name);
  await press(m, "Search");
  await press(m, `Choose ${who.name}`);
  await press(m, `Invite ${who.name}`);
  await press(m, "Send invitation");
  await sees(m, `Waiting for ${who.name} to answer your invitation`);
}
async function acceptStudy(m, id) {
  await go(m, `/blind-validation/${id}`);
  const f = form(m, "Answer the invitation");
  await tick(f);
  await press(m, "Accept the study", f);
  await sees(m, /Waiting for the protocol from/);
}
async function sendPackage(m, formName, label, words, file) {
  const f = form(m, formName);
  await field(m, label, f).fill(words);
  if (file) await f.locator("input[type=file]").setInputFiles({ name: file, mimeType: "text/csv", buffer: Buffer.from("sample,value\n1,2\n") });
  if (await f.getByRole("checkbox").count()) await tick(f);
  await f.locator("button[type=submit]").click();
}
async function agreeProtocol(team, lab, id) {
  await go(team, `/blind-validation/${id}`);
  await sendPackage(team, "Send the protocol", "Protocol", "Measure 12 samples at 20 degrees.");
  await sees(team, /Waiting for .* to agree to the protocol/);
  await go(lab, `/blind-validation/${id}`);
  await sees(lab, "Measure 12 samples at 20 degrees.");
  await press(lab, "Agree to the protocol");
  await press(lab, "Agree");
}
const SECRET = "Activity falls by 40 percent";

async function blindValidation(browser, w, paid) {
  const team = await member(browser, "team", w.team), lab = await member(browser, "lab", w.lab), lab2 = await member(browser, "lab2", w.lab2);
  const outsider = members.find((m) => m.key === "outsider") ?? await member(browser, "outsider", w.outsider);
  let id = "";
  const title = `Does freezing change enzyme X? ${RUN}`;
  await step("BV: empty list, then the team creates an unpaid study and seals its prediction", async () => {
    await go(team, "/blind-validation");
    await sees(team, "No studies yet");
    await look(team, "bv-empty");
    id = await newStudy(team, title, { unpaidOnly: !paid });
    await look(team, "bv-seal");
    await sendPackage(team, "Seal the prediction", "Your prediction", `${SECRET}, plus or minus 5.`, "expected.csv");
    await sees(team, "Choose a lab");
  });
  await step("BV: a connected person is not offered as a lab, an independent one is invited", async () => {
    await field(team, "Find somebody to run the study").fill(w.friend.name);
    await press(team, "Search");
    await sees(team, /not listed because they are not independent/);
    check(await team.page.getByRole("button", { name: `Choose ${w.friend.name}` }).count() === 0, "a connected person can be chosen");
    await look(team, "bv-pick-lab");
    await invite(team, w.lab);
    await look(team, "bv-invited-team");
  });
  await step("BV: an outsider cannot open the study", async () => {
    await refused(outsider, /404 GET \/v1\/blindvalidation\/(studies|public)\//, async () => {
      await outsider.page.goto(`${WEB}/blind-validation/${id}`);
      await sees(outsider, /not found/i);
      check(!(await text(outsider)).includes(title), "the outsider reads the title");
      await look(outsider, "bv-outsider");
    });
  });
  await step("BV: the lab opens its notification, sees no prediction, and accepts", async () => {
    await openNotice(lab, "Invitation to run a blind validation");
    await lab.page.waitForURL(new RegExp(`/blind-validation/${id}`));
    await sees(lab, /invites you to run this study/);
    await look(lab, "bv-invited-lab");
    await acceptStudy(lab, id);
  });
  await step("BV: the lab asks for a change and then agrees to the new protocol", async () => {
    await go(team, `/blind-validation/${id}`);
    await sendPackage(team, "Send the protocol", "Protocol", "Measure 6 samples.");
    await sees(team, /Waiting for .* to agree/);
    await go(lab, `/blind-validation/${id}`);
    await sees(lab, "Measure 6 samples.");
    await look(lab, "bv-protocol-lab");
    await press(lab, "Ask for a change");
    await field(lab, "What should change?").fill("Six samples are too few. Please make it twelve.");
    await press(lab, "Send the request");
    await sees(lab, /Waiting for the protocol from/);
    await go(team, `/blind-validation/${id}`);
    await sees(team, "Six samples are too few. Please make it twelve.");
    await look(team, "bv-change-team");
    const f = form(team, "Send the protocol");
    await field(team, "Protocol", f).fill("Measure 12 samples at 20 degrees.");
    await press(team, "Send the new protocol", f);
    await sees(team, /Waiting for .* to agree/);
    await go(lab, `/blind-validation/${id}`);
    await sees(lab, "Measure 12 samples at 20 degrees.");
    await press(lab, "Agree to the protocol");
    await press(lab, "Agree");
    await sees(lab, "Run the experiment and send your result");
    check(!(await text(lab)).includes(SECRET), "the lab reads the prediction");
  });
  await step("BV: the team can no longer cancel a running study", async () => {
    await go(team, `/blind-validation/${id}`);
    await sees(team, /is running the experiment/);
    check(await team.page.getByRole("button", { name: "Cancel the study" }).count() === 0, "cancel is offered");
    await look(team, "bv-running-team");
  });
  await step("BV: the lab sends its result and both open together", async () => {
    await go(lab, `/blind-validation/${id}`);
    await sendPackage(lab, "Send the result", "Result", "Activity fell by 12 percent.", "raw.csv");
    await sees(lab, `${SECRET}, plus or minus 5.`);
    await sees(lab, "Activity fell by 12 percent.");
    await openNotice(team, "Blind validation opened: prediction and result are both visible");
    await sees(team, "Activity fell by 12 percent.");
    const [d] = await Promise.all([team.page.waitForEvent("download"), press(team, "Download raw.csv")]);
    check(readFileSync(await d.path(), "utf8") === "sample,value\n1,2\n", "the file changed on the way");
    await look(team, "bv-opened-team");
  });
  await step("BV: each side reads the outcome, both agree to publish, everybody can read it", async () => {
    for (const [m, label] of [[team, "It did not"], [lab, "It did not"]]) {
      await go(m, `/blind-validation/${id}`);
      const f = form(m, "Your reading");
      await f.getByText(label, { exact: true }).click();
      await field(m, "Why (optional)", f).fill("The drop was smaller than predicted.");
      await press(m, "Save your reading", f);
      await sees(m, "Change your reading");
      await press(m, "Publish now");
      await press(m, "Agree");
      await sees(m, m === team ? /You agreed to publish/ : /See the published record/);
    }
    await go(outsider, "/blind-validation");
    await outsider.page.getByRole("tab", { name: "Published" }).click();
    await sees(outsider, title);
    await sees(outsider, /Both sides: the prediction did not hold/);
    await look(outsider, "bv-published-list");
    await outsider.page.getByText(title).click();
    await sees(outsider, `${SECRET}, plus or minus 5.`);
    await sees(outsider, "Measure 12 samples at 20 degrees.");
    await look(outsider, "bv-record");
  });
  await step("BV: a lab declines, the invitation to the next one runs out, the team cancels", async () => {
    const other = await newStudy(team, `Is buffer B stable? ${RUN}`);
    await sendPackage(team, "Seal the prediction", "Your prediction", "It is stable.");
    await sees(team, "Choose a lab");
    await invite(team, w.lab);
    await go(lab, `/blind-validation/${other}`);
    await lab.page.getByRole("button", { name: "Decline", exact: true }).click();
    await press(lab, "Decline");
    await lab.page.waitForURL(/\/blind-validation$/);
    await go(team, `/blind-validation/${other}`);
    await invite(team, w.lab2);
    helper("age", "blindvalidation_studies", other, "invited_at");
    helper("job", "blindvalidation");  // one minute is not fourteen days: the invitation stays
    await go(lab2, `/blind-validation/${other}`);
    await sees(lab2, /invites you to run this study/);
    await go(team, `/blind-validation/${other}`);
    await press(team, "Cancel the study");
    await press(team, "Cancel the study");
    await sees(team, "This study was cancelled");
    await look(team, "bv-cancelled");
  });
  let kept = "";
  await step("BV: only the team can open: a key file, a result nobody sees yet, a wrong file refused, then opened", async () => {
    kept = await newStudy(team, `Does pH change protein Y? ${RUN}`);
    const f = form(team, "Seal the prediction");
    await field(team, "Your prediction", f).fill("No change below pH 9.");
    await f.getByText("Only you can open it").click();
    await tick(f);
    const [d] = await Promise.all([team.page.waitForEvent("download"), press(team, "Seal the prediction", f)]);
    const key = readFileSync(await d.path(), "utf8");
    await sees(team, "Choose a lab");
    await invite(team, w.lab2);
    await acceptStudy(lab2, kept);
    await agreeProtocol(team, lab2, kept);
    await sees(lab2, "Run the experiment and send your result");
    await sendPackage(lab2, "Send the result", "Result", "It changes from pH 8.");
    await sees(lab2, /Waiting for .* to open the prediction/);
    await openNotice(team, "The lab's result is in: open your prediction to see it");
    await sees(team, "The result is in: open your prediction");
    check(!(await text(team)).includes("It changes from pH 8."), "the team reads the result before opening");
    await look(team, "bv-open-team");
    const other = JSON.stringify({ ...JSON.parse(key), study_id: "x", study: "Another study" });
    await team.page.locator("#bv-key").setInputFiles({ name: "wrong.json", mimeType: "application/json", buffer: Buffer.from(other) });
    await sees(team, /belongs to another study/);
    await team.page.locator("#bv-key").setInputFiles({ name: "right.json", mimeType: "application/json", buffer: Buffer.from(key) });
    await sees(team, "It changes from pH 8.");
    await sees(team, "No change below pH 9.");
  });
  await step("BV: an outcome nobody signs off is published by itself on its date", async () => {
    helper("age", "blindvalidation_studies", kept, "publish_at");
    helper("job", "blindvalidation");
    await refused(outsider, /404 GET .*\/studies\//, async () => {
      await go(outsider, `/blind-validation/${kept}`);
      await sees(outsider, "It changes from pH 8.");
    });
  });
  await step("BV: a prediction that is not opened in time is recorded as withheld, and can be opened late with the saved key", async () => {
    const s = await newStudy(team, `Does light matter for Z? ${RUN}`);
    const f = form(team, "Seal the prediction");
    await field(team, "Your prediction", f).fill("Light does not matter.");
    await f.getByText("Only you can open it").click();
    await tick(f);
    await Promise.all([team.page.waitForEvent("download"), press(team, "Seal the prediction", f)]);
    await sees(team, "Choose a lab");
    await invite(team, w.lab);
    await acceptStudy(lab, s);
    await agreeProtocol(team, lab, s);
    await sees(lab, "Run the experiment and send your result");
    await sendPackage(lab, "Send the result", "Result", "Light matters a lot.");
    await sees(lab, /Waiting for .* to open the prediction/);
    helper("age", "blindvalidation_studies", s, "open_by");
    helper("job", "blindvalidation");
    await go(lab, `/blind-validation/${s}`);
    await sees(lab, /did not open its prediction in time/);
    await look(lab, "bv-withheld-lab");
    await go(team, `/blind-validation/${s}`);
    await press(team, "Open the prediction");
    await sees(team, "Light does not matter.");
    await sees(team, /opened late/);
  });
  await step("BV: no result by the deadline ends the study for both", async () => {
    const s = await newStudy(team, `Will it dissolve? ${RUN}`);
    await sendPackage(team, "Seal the prediction", "Your prediction", "It dissolves.");
    await sees(team, "Choose a lab");
    await invite(team, w.lab);
    await acceptStudy(lab, s);
    await agreeProtocol(team, lab, s);
    await sees(lab, "Run the experiment and send your result");
    helper("age", "blindvalidation_studies", s, "result_deadline");
    helper("job", "blindvalidation");
    await go(lab, `/blind-validation/${s}`);
    await sees(lab, "This study ended without a result");
    await look(lab, "bv-expired");
  });
  if (!paid) return;
  await step("BV: a paid study: escrow, funded by the card partner, the lab hands in and is paid", async () => {
    const s = await newStudy(team, `Paid: is assay Q linear? ${RUN}`, { price: "120.50" });
    await sendPackage(team, "Seal the prediction", "Your prediction", "It is linear.");
    await sees(team, "Choose a lab");
    await invite(team, w.lab);
    await acceptStudy(lab, s);
    await agreeProtocol(team, lab, s);
    await sees(lab, /Waiting for .* to pay into escrow/);
    await look(lab, "bv-paid-lab-waits");
    await go(team, `/blind-validation/${s}`);
    await sees(team, "Pay into escrow so the lab can start");
    await press(team, "Sign and pay into escrow");
    await press(team, "Sign and pay");
    await sees(team, /payment page|card partner/i);
    await look(team, "bv-pay");
    helper("funded", s);
    await go(lab, `/blind-validation/${s}`);
    await sees(lab, "Run the experiment and send your result");
    await sendPackage(lab, "Send the result", "Result", "It is not linear.");
    await sees(lab, "It is linear.");
    await go(lab, `/blind-validation/${s}`);
    await sees(lab, /The lab was paid|on its way/);
    await look(lab, "bv-paid-opened");
    await lab.page.getByRole("link", { name: "See the agreement" }).first().click();
    await lab.page.waitForURL(/\/escrow\//);
  });
}

// ---- Outside Testers --------------------------------------------------------------------------------------------------
const SYSTEM = `import sys
q = open(sys.argv[1]).read().strip()
try:
    a, b = q.split("+")
    out = str(int(a) + int(b) + (1 if int(a) > 99 else 0))
except ValueError:
    out = "I only add two whole numbers."
open(sys.argv[2], "w").write(out)
`;
async function report(m, id, title, body, severity, evidence) {
  await go(m, `/outside-testers/${id}`);
  await m.page.getByRole("button", { name: "Report a finding" }).first().click();
  const f = form(m, "Report a finding");
  await field(m, "Title", f).fill(title);
  await field(m, "What goes wrong", f).fill(body);
  if (severity) await pick(m, field(m, "How serious is it", f), severity);
  if (evidence) await f.getByRole("checkbox").first().check();
  await press(m, "Send the finding", f);
  await card(m, title).waitFor();
}
const card = (m, title) => m.page.getByRole("article", { name: title });
async function pick(m, control, label) {
  if (await control.evaluate((e) => e.tagName === "SELECT")) return control.selectOption({ label });
  await control.click();
  await m.page.getByRole("option", { name: label, exact: true }).click();
}
async function findings(m, id, tab = "Findings") {
  await go(m, `/outside-testers/${id}`);
  await m.page.getByRole("tab", { name: tab }).click();
}

async function outsideTesters(browser, w, opts) {
  const owner = await member(browser, "owner", w.owner), arbiter = await member(browser, "arbiter", w.arbiter);
  const tester = await member(browser, "tester", w.tester), tester2 = await member(browser, "tester2", w.tester2), arbiter2 = await member(browser, "arbiter2", w.arbiter2);
  const outsider = members.find((m) => m.key === "outsider") ?? await member(browser, "outsider", w.outsider);
  const title = `Mistakes in our adder ${RUN}`;
  const real = opts.room === "real";
  let id = "";
  await step("OT: the owner writes a programme and asks an arbiter", async () => {
    await go(owner, "/outside-testers");
    await sees(owner, "Nothing here yet");
    await look(owner, "ot-empty");
    await go(owner, "/outside-testers/new");
    const f = form(owner, "New programme");
    await field(owner, "Title", f).fill(title);
    await field(owner, "Name and version of the system", f).fill("adder 1");
    await pick(owner, field(owner, "What is tested", f), "Calculation");
    await field(owner, "Field testers must know", f).fill("Hydrology");
    await field(owner, "What testers may try", f).fill("Any sum of two whole numbers.");
    await field(owner, "What counts as a finding", f).fill("A wrong sum that comes back every time.");
    await field(owner, /^Rules/, f).fill("One finding for each problem.");
    if (opts.paid_available) { await field(owner, /^Low/, f).fill("50"); await field(owner, /^High/, f).fill("200"); await field(owner, /^Critical/, f).fill("500"); }
    await field(owner, "Find an arbiter", f).fill(w.arbiter.name);
    await press(owner, "Search", f);
    await press(owner, `Choose ${w.arbiter.name}`, f);
    await look(owner, "ot-new");
    await press(owner, "Create the programme", f);
    await owner.page.waitForURL(/\/outside-testers\/(?!new)[^/]+$/);
    await sees(owner, "Add the system to test");
    id = at(owner);
  });
  await step("OT: it stays closed to testers until the arbiter accepts", async () => {
    await go(tester, `/outside-testers/${id}`);
    await sees(tester, "Not open yet");
    await openNotice(arbiter, "You are asked to be the independent arbiter of a testing programme");
    await sees(arbiter, "Will you be the arbiter?");
    await look(arbiter, "ot-nominated");
    await press(arbiter, "Accept");
    await press(arbiter, "Accept");
    await sees(arbiter, "You are the arbiter");
  });
  await step("OT: the owner adds the system; a file without main.py is refused", async () => {
    await go(owner, `/outside-testers/${id}`);
    const f = form(owner, "Add the system");
    await f.locator("input[type=file]").setInputFiles({ name: "adder.py", mimeType: "text/x-python", buffer: Buffer.from(SYSTEM) });
    await press(owner, "Add the system", f);
    await sees(owner, /must be called main.py/);
    await f.locator("input[type=file]").setInputFiles({ name: "main.py", mimeType: "text/x-python", buffer: Buffer.from(SYSTEM) });
    await press(owner, "Add the system", f);
    await sees(owner, "Open for testers");
    await look(owner, "ot-owner-open");
  });
  await step("OT: somebody without work in the field is refused with the reason", async () => {
    await go(outsider, "/outside-testers");
    await outsider.page.getByRole("tab", { name: "Open programmes" }).click();
    await sees(outsider, title);
    await look(outsider, "ot-browse");
    await outsider.page.getByText(title).click();
    const f = form(outsider, "Ask to test");
    await tick(f);
    await look(outsider, "ot-ask");
    await refused(outsider, /403 POST .*\/enroll$/, async () => {
      await press(outsider, "Ask to test", f);
      await sees(outsider, /verified credentials in this field are required/i);
    });
  });
  await step("OT: two specialists ask, the owner checks them and lets them in", async () => {
    for (const t of [tester, tester2]) {
      await go(t, `/outside-testers/${id}`);
      const f = form(t, "Ask to test");
      await tick(f);
      await press(t, "Ask to test", f);
      await sees(t, "Waiting for the owner");
    }
    await openNotice(owner, "Somebody asks to test your system");
    await owner.page.getByRole("tab", { name: "Testers" }).click();
    await sees(owner, w.tester.name);
    await look(owner, "ot-testers");
    for (const t of [w.tester, w.tester2]) await press(owner, `Let ${t.name} test`);
    await owner.page.getByRole("button", { name: "End access" }).nth(1).waitFor();
  });
  await step(`OT: the tester asks questions in the ${opts.room} room and closes it`, async () => {
    await openNotice(tester, "You were accepted as an outside tester");
    await press(tester, "Go to the room");
    await press(tester, "Open the room");
    for (const q of ["2+2", "100+1", "hello"]) {
      await field(tester, "Your question").fill(q);
      await press(tester, "Ask");
      await tester.page.locator("main ol").getByText(q, { exact: true }).waitFor({ timeout: 60000 });
    }
    if (real) { await sees(tester, "102", { exact: true }); await sees(tester, "I only add two whole numbers."); } else await sees(tester, /Practice mode/);
    await look(tester, "ot-room");
    await press(tester, "Close the room");
    await press(tester, "Close");
    await tester.page.getByRole("button", { name: "Open the room" }).waitFor();
  });
  await step("OT: a finding with an answer from the room; the owner lowers it, the arbiter raises it back", async () => {
    await tester.page.getByRole("button", { name: "Report a finding" }).first().click();
    const f = form(tester, "Report a finding");
    await field(tester, "Title", f).fill("Large sums are one too high");
    await field(tester, "What goes wrong", f).fill("100+1 gives 102. It should be 101.");
    await pick(tester, field(tester, "How serious is it", f), "High");
    await f.getByRole("checkbox").nth(1).check();
    await look(tester, "ot-write");
    await press(tester, "Send the finding", f);
    await card(tester, "Large sums are one too high").waitFor();
    await openNotice(owner, "A new finding waits for your answer");
    await owner.page.getByRole("tab", { name: "Findings" }).click();
    const c = card(owner, "Large sums are one too high");
    await pick(owner, field(owner, "How serious is it", c), "Low");
    await field(owner, "Note to the tester", c).fill("Few people add numbers above 99.");
    await look(owner, "ot-triage");
    await press(owner, "Send the answer", c);
    await c.getByText(/Accepted/).first().waitFor();
    await findings(tester, id);
    const t = card(tester, "Large sums are one too high");
    await t.getByText("Few people add numbers above 99.").waitFor();
    await press(tester, "Ask the arbiter", t);
    await field(tester, "Your statement", t).fill("Every sum above 99 is wrong.");
    await t.locator("form button[type=submit]").click();
    await t.getByText(/With the arbiter/).waitFor();
    await openNotice(arbiter, "A finding needs your decision as arbiter");
    await arbiter.page.getByRole("tab", { name: "Decide" }).click();
    const a = card(arbiter, "Large sums are one too high");
    await pick(arbiter, field(arbiter, "How serious is it", a), "High");
    await field(arbiter, "Your reasons", a).fill("Half of the allowed questions are affected.");
    await look(arbiter, "ot-decide");
    await press(arbiter, "Send the decision", a);
    await a.getByText(/High severity/).waitFor();
    await findings(tester, id);
    await t.getByText("Half of the allowed questions are affected.").waitFor();
    if (opts.paid_available) check(await t.getByRole("link", { name: /See the (second )?agreement/ }).count() === 2, "the bounty has no two agreements (first and the rest)");
    await look(tester, "ot-decided-tester");
  });
  await step("OT: a duplicate is told to the owner only", async () => {
    await report(tester2, id, "Large sums are one too high.", "100+1 gives 102. It should be 101.", "High");
    check(!/looks like|same as/i.test(await text(tester2)), "the tester learns that it looks like another finding");
    await findings(owner, id);
    const c = card(owner, "Large sums are one too high.").filter({ has: owner.page.getByRole("form") });
    await c.getByText(/Only you see this hint/).waitFor();
    await c.getByText("Duplicate", { exact: true }).click();
    await look(owner, "ot-duplicate");
    await press(owner, "Send the answer", c);
    await owner.page.getByText(/Already reported/).first().waitFor();
    await findings(tester2, id);
    await sees(tester2, /Already reported/);
    check(!(await text(tester2)).includes(w.tester.name), "the tester learns whose finding was first");
  });
  await step("OT: a turned-down finding goes to the arbiter, who agrees with the owner; it can be asked once", async () => {
    await report(tester, id, "It answers words with a sentence", "hello gives a sentence, not a number.", "Low");
    await findings(owner, id);
    const c = card(owner, "It answers words with a sentence");
    await c.getByText("Turn down", { exact: true }).click();
    await field(owner, "Your reason", c).fill("The rules only cover sums.");
    await press(owner, "Send the answer", c);
    await c.getByText(/Not accepted/).waitFor();
    await findings(tester, id);
    const t = card(tester, "It answers words with a sentence");
    await press(tester, "Ask the arbiter", t);
    await field(tester, "Your statement", t).fill("It should say that it cannot help.");
    await t.locator("form button[type=submit]").click();
    await t.getByText(/With the arbiter/).waitFor();
    await findings(arbiter, id, "Decide");
    const a = card(arbiter, "It answers words with a sentence");
    await a.getByText("It is not", { exact: true }).click();
    await field(arbiter, "Your reasons", a).fill("Words are outside the rules.");
    await press(arbiter, "Send the decision", a);
    await a.getByText(/Not accepted/).waitFor();
    await findings(tester, id);
    await t.getByText("Words are outside the rules.").waitFor();
    check(await t.getByRole("button", { name: "Ask the arbiter" }).count() === 0, "the arbiter can be asked twice");
  });
  let late = "";
  await step("OT: an owner who stays silent cannot stop the arbiter or the public date", async () => {
    await report(tester, id, "Negative numbers fail", "-1+1 is refused.", "Medium");
    const r = await tester.page.request.get(`${API}/v1/outsidetesters/programmes/${id}/findings`, { headers: { Authorization: `Bearer dev:${w.tester.id}` } });
    late = (await r.json()).find((x) => x.title === "Negative numbers fail").id;
    helper("age", "outsidetesters_findings", late, "triage_due_at", "disclose_at");
    helper("job", "outsidetesters");
    await go(outsider, `/outside-testers/${id}`);
    await sees(outsider, /the owner has not answered/);
    check(!(await text(outsider)).includes("-1+1 is refused."), "the details are public before the tester published them");
    await openNotice(tester, "The owner did not answer your finding in time: you can ask the arbiter");
    await tester.page.getByRole("tab", { name: "Findings" }).click();
    const t = card(tester, "Negative numbers fail");
    await press(tester, "Publish the details", t);
    await press(tester, "Publish", t);
    await t.getByText("The details are public").first().waitFor();
    await press(tester, "Ask the arbiter", t);
    await field(tester, "Your statement", t).fill("Nobody answered.");
    await t.locator("form button[type=submit]").click();
    await t.getByText(/With the arbiter/).waitFor();
    await go(outsider, `/outside-testers/${id}`);
    await sees(outsider, "-1+1 is refused.");
    await look(outsider, "ot-public");
  });
  await step("OT: an arbiter who is late can be replaced, and the new one decides", async () => {
    helper("age", "outsidetesters_findings", late, "dispute_due_at");
    helper("job", "outsidetesters");
    await go(owner, `/outside-testers/${id}`);
    await press(owner, "Name another arbiter");
    await field(owner, "Find an arbiter").fill(w.arbiter2.name);
    await press(owner, "Search");
    await press(owner, `Choose ${w.arbiter2.name}`);
    await press(owner, `Ask ${w.arbiter2.name}`);
    await press(owner, "Ask");
    await sees(owner, "Waiting for the arbiter");
    await go(arbiter2, `/outside-testers/${id}`);
    await press(arbiter2, "Accept");
    await press(arbiter2, "Accept");
    await sees(arbiter2, "You are the arbiter");
    await findings(arbiter2, id, "Decide");
    const a = card(arbiter2, "Negative numbers fail");
    await field(arbiter2, "Your reasons", a).fill("A negative number is a whole number.");
    await press(arbiter2, "Send the decision", a);
    await a.getByText(/Accepted/).first().waitFor();
    await refused(arbiter, /never/, () => go(arbiter, `/outside-testers/${id}`));
    check(await arbiter.page.getByRole("tab", { name: "Decide" }).count() === 0, "the former arbiter still decides");
  });
  await step("OT: a withdrawn finding is erased, a tester leaves, the owner ends an access with a reason", async () => {
    await report(tester2, id, "Sent by mistake", "Please ignore this.", "Low");
    const t = card(tester2, "Sent by mistake");
    await press(tester2, "Withdraw", t);
    await press(tester2, "Withdraw", t);
    await card(tester2, "[withdrawn]").waitFor();
    check(!(await text(tester2)).includes("Please ignore this."), "the text is still there");
    await go(tester2, `/outside-testers/${id}`);
    await press(tester2, "Stop testing");
    await press(tester2, "Stop");
    await sees(tester2, "Ask to test this system");
    await go(owner, `/outside-testers/${id}`);
    await owner.page.getByRole("tab", { name: "Testers" }).click();
    await press(owner, "End access");
    await owner.page.getByRole("textbox", { name: "Why? The tester reads this." }).fill("The test period is over.");
    await press(owner, "End access");
    await sees(owner, /Access ended: The test period is over/);
    await go(tester, `/outside-testers/${id}`);
    await sees(tester, "Your access has ended");
    await sees(tester, "The test period is over.");
    await look(tester, "ot-ended-tester");
  });
  await step("OT: the owner closes the programme; what was found stays readable", async () => {
    await go(owner, `/outside-testers/${id}`);
    await press(owner, "Close the programme");
    await press(owner, "Close");
    await sees(owner, "This programme is closed");
    await go(outsider, `/outside-testers/${id}`);
    await sees(outsider, real ? /^1 independent specialist tested/ : /independent specialist/);
    await sees(outsider, /not a certificate/);
    await look(outsider, "ot-closed");
    await go(owner, "/outside-testers");
    await sees(owner, title);
    await look(owner, "ot-mine-owner");
  });
}

const w = helper("seed", RUN);
const api = async (path) => (await fetch(`${API}/v1${path}`, { headers: { Authorization: `Bearer dev:${w.outsider.id}` } })).json();
const [bvOptions, otOptions] = [await api("/blindvalidation/options"), await api("/outsidetesters/options")];
console.log(`payments ${bvOptions.paid_available ? "on" : "off"}, room ${otOptions.room}, screenshots in ${SHOTS}`);
const browser = await chromium.launch();
try {
  if (ONLY !== "ot") await blindValidation(browser, w, bvOptions.paid_available);
  for (const m of members.splice(0)) await m.context.close();
  if (ONLY !== "bv") await outsideTesters(browser, w, otOptions);
} catch (e) {
  results.push({ name: "walk", ok: false });
  console.log(`FAIL walk: ${e?.stack ?? e}`);
} finally {
  await browser.close();
}
const failed = results.filter((r) => !r.ok).length;
console.log(`${results.length - failed}/${results.length} steps passed`);
process.exit(failed);
