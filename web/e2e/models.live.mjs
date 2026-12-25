// Live walk of House Exam and Field Verdict (with the staff verdict queue) in Chromium against the REAL API, database
// and worker. Everything goes through the screens; only people, a group and confirmed papers are put in the database.
// The AI answers are scripted and the group's own model is a stand-in on this machine (models.live.helper.py), but the
// guarded client, the exam runner and the worker are the real ones. Exit code = number of failed steps.
//
// How to run (an empty Postgres with pgvector; dev auth, never a deployment):
//   export AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=all AGORA_DATABASE_URL=postgresql+psycopg://... \
//     AGORA_CORS_ORIGINS=http://localhost:3113 AGORA_FIELDVERDICT_MIN_VOTERS=3 AGORA_FIELDVERDICT_MIN_VOTES=2 PYTHONPATH=$PWD/services
//   for m in RULEBOOKS GRANTSHELF LABREFS HUMANHAND COOPMODEL; do export AGORA_FLAG_$m=1; done    # Home asks for these cards
//   (cd services && .venv/bin/alembic upgrade head)
//   services/.venv/bin/python web/e2e/models.live.helper.py serve 8113 &     # the API
//   services/.venv/bin/python web/e2e/models.live.helper.py models 8193 &    # the stand-in model servers (also 8443)
//   (cd web && NEXT_PUBLIC_DEV_AUTH=1 NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_API_URL=http://localhost:8113 npx next dev -p 3113) &
//   AGORA_LIVE_WEB_URL=http://localhost:3113 AGORA_LIVE_API_URL=http://localhost:8113 AGORA_LIVE_MODEL_URL=http://127.0.0.1:8193 node web/e2e/models.live.mjs
// AGORA_LIVE_PY = the Python to use (default services/.venv/bin/python); AGORA_LIVE_WEB_SHOTS = folder for screenshots;
// WALK_ONLY=exam or verdict walks one feature.
import { execFile } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const require = createRequire(import.meta.url);
const env = process.env;
const [WEB, API, MODEL] = [env.AGORA_LIVE_WEB_URL, env.AGORA_LIVE_API_URL, env.AGORA_LIVE_MODEL_URL];
if (!(WEB && API && MODEL)) {
  console.log("SKIP: needs a running API, web app and stand-in model server (see the header)");
  process.exit(0);
}
const { chromium } = require("playwright");
const ROOT = fileURLToPath(new URL("../../", import.meta.url));
const PY = env.AGORA_LIVE_PY || join(ROOT, "services/.venv/bin/python");
const SHOTS = env.AGORA_LIVE_WEB_SHOTS || mkdtempSync(join(tmpdir(), "agora-models-shots-"));
const TMP = mkdtempSync(join(tmpdir(), "agora-models-walk-"));
mkdirSync(SHOTS, { recursive: true });
const exec = promisify(execFile);  // not the blocking kind: the browser's own requests must go on meanwhile
const helper = async (...args) => (await exec(PY, [join(ROOT, "web/e2e/models.live.helper.py"), ...args], { encoding: "utf8" })).stdout.trim();
const ids = JSON.parse((await helper("seed")).split("\n").pop());
const browser = await chromium.launch();
const results = [];
const trouble = [];
const people = {};
const check = (c, m) => { if (!c) throw new Error(m); };

async function step(name, fn) {
  if (env.WALK_ONLY && !name.startsWith(env.WALK_ONLY)) return;
  const seen = trouble.length;
  let why = "";
  try { await fn(); } catch (e) { why = String(e?.message ?? e).split("\n").slice(0, 4).join(" | "); }
  if (!why && trouble.length > seen) why = trouble.slice(seen).join(" ; ");
  results.push({ name, ok: !why, why });
  console.log(`${why ? "FAIL" : "PASS"} ${name}${why ? `: ${why}` : ""}`);
  if (why) for (const [k, p] of Object.entries(people)) await p.page.screenshot({ fullPage: true, path: join(SHOTS, `FAIL-${results.length}-${k}.png`) }).catch(() => undefined);
}

/** Signed in through the sign-in form. `allow`: refusals a step expects, as "403 /path-part"; anything else counts as trouble. */
async function person(key, roles = "") {
  if (people[key]) return people[key];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(90000);
  const me = { key, page, allow: [] };
  const expected = (t) => me.allow.some((a) => { const [status, part] = a.split(" "); return t.includes(status) && t.includes(part); });
  page.on("pageerror", (e) => trouble.push(`[${key}] page error ${e.message}`));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    if (/Failed to load resource/.test(m.text()) && m.location().url.startsWith(API)) return;  // counted by status below
    trouble.push(`[${key}] console ${m.text().slice(0, 300)} ${m.location().url}`);
  });
  page.on("response", (r) => {
    const t = `${r.status()} ${r.request().method()} ${r.url()}`;
    if (r.status() >= 400 && !expected(t)) trouble.push(`[${key}] ${t}`);
  });
  await page.goto(`${WEB}/signin`);
  await page.locator("#dev-user").fill(roles ? `${ids[key]}:${roles}` : ids[key]);
  await page.locator("form:has(#dev-user) button").last().click();
  await page.waitForURL(/\/home/, { timeout: 90000 });
  await page.getByRole("button", { name: "I accept" }).click();
  return (people[key] = me);
}
async function expecting(me, refusals, fn) {
  me.allow = refusals;
  try { await fn(); } finally { await me.page.waitForTimeout(200); me.allow = []; }
}
const btn = (scope, name, exact = true) => scope.getByRole("button", { name, exact });
const tab = (page, name) => page.getByRole("tab", { name }).click();
const sheet = (page) => page.getByRole("dialog");
const said = (page, text) => page.getByText(text).first().waitFor({ timeout: 90000 });
async function choose(page, field, option) {
  await page.getByLabel(field, { exact: true }).click();
  await page.getByRole("option", { name: option }).first().click();
}
/** 360 px and 1280 px, with a check that nothing sticks out sideways. */
async function shot(me, name) {
  const { page } = me;
  for (const [size, width, height] of [["phone", 360, 780], ["desk", 1280, 900]]) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(350);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    await page.screenshot({ path: join(SHOTS, `${name}-${size}.png`), fullPage: true });
    check(wide <= width + 1, `${name} is ${wide}px wide on a ${width}px screen`);
  }
}

// ================================================== House Exam ==================================================
let exam = "";
const SUMS = [[17, 25], [12, 31], [44, 19], [23, 8], [61, 14], [35, 35]];

await step("exam: a group member creates an exam", async () => {
  const ada = await person("ada");
  await ada.page.goto(`${WEB}/house-exam`);
  await said(ada.page, "No exam yet");
  await shot(ada, "exam-empty");
  await btn(ada.page, "New exam").click();
  await sheet(ada.page).getByLabel("Name of the exam").fill("Buffer methods");
  await btn(sheet(ada.page), "Create exam").click();
  await ada.page.waitForURL(/\/house-exam\/.+/);
  exam = ada.page.url();
  await said(ada.page, "Start with questions from your own work");
});

async function write(me, q, kind, answer, more = async () => undefined) {
  const { page } = me;
  await btn(page, "Write a question").click();
  const s = sheet(page);
  await s.getByLabel("Question", { exact: true }).fill(q);
  if (kind) await choose(page, "Kind of answer", kind);
  await s.getByLabel("Right answer").fill(answer);
  await more(s);
  await btn(s, "Save as a draft").click();
  await page.getByRole("list", { name: "Drafts to review" }).getByText(q).waitFor();
  await page.locator("[role=dialog]").waitFor({ state: "detached" });
}

await step("exam: another member writes a draft, the admin approves it", async () => {
  const ben = await person("ben");
  await ben.page.goto(`${WEB}/house-exam`);
  await ben.page.getByRole("link", { name: "Buffer methods" }).click();
  await write(ben, `What is ${SUMS[0][0]} plus ${SUMS[0][1]}?`, "A number", "not a number").then(() => check(false, "a word was taken as a number"), () => undefined);
  await said(ben.page, "Write the right answer as a plain number");
  await sheet(ben.page).getByLabel("Right answer").fill(String(SUMS[0][0] + SUMS[0][1]));
  await btn(sheet(ben.page), "Save as a draft").click();
  await ben.page.getByRole("list", { name: "Drafts to review" }).getByText("What is 17 plus 25?").waitFor();
  const ada = await person("ada");
  await ada.page.reload();
  await said(ada.page, "1 draft question waits for someone in the group");
  await shot(ada, "exam-draft");
  await btn(ada.page, "Approve").click();
  await said(ada.page, "Approved. It is in the exam.");
});

await step("exam: more questions of every kind, one changed before approval, one kept from real use", async () => {
  const ada = await person("ada");
  for (const [a, b] of SUMS.slice(1)) await write(ada, `What is ${a} plus ${b}?`, "A number", String(a + b));
  await write(ada, "Which noble gas do we fill the glove box with?", "An exact word or value", "Argon");
  await write(ada, "Why is the protein in a buffer?", "", "It keeps the pH stable.", (s) => s.getByLabel(/What a good answer must contain/).fill("Mentions pH."));
  const drafts = ada.page.getByRole("list", { name: "Drafts to review" }).getByRole("listitem");
  await drafts.nth(6).waitFor();
  const last = drafts.last();
  await btn(last, "Change, then approve").click();
  await ada.page.getByRole("form", { name: "Save and approve" }).getByLabel("Question", { exact: true }).fill("Why do we keep the protein in a buffer?");
  await btn(ada.page, "Save and approve").click();
  for (let n = 6; n > 0; n--) {
    await ada.page.waitForFunction((k) => document.querySelectorAll('ul[aria-label="Drafts to review"] > li').length === k, n);
    await btn(drafts.first(), "Approve").click();
  }
  await said(ada.page, "No draft waits for review.");
  await btn(ada.page, "Keep a real one").click();
  const s = sheet(ada.page);
  await s.getByLabel("What you asked").fill("Why do we thaw samples on ice?");
  await s.getByLabel("What the AI answered").fill("To save time.");
  await s.getByLabel("That answer was right").uncheck();
  await s.getByLabel("The right answer").fill("To slow down proteases.");
  await btn(s, "Keep as a question").click();
  await ada.page.getByRole("list", { name: "Questions in the exam" }).getByText("Why do we thaw samples on ice?").waitFor();
  await shot(ada, "exam-questions");
});

await step("exam: AI drafts need the member's own opt-in; a draft can be thrown away", async () => {
  const { page } = await person("ada");
  await btn(page, "Draft from notes").click();
  await said(page, "AI features are off for you");
  await page.getByRole("link", { name: "Open AI settings" }).click();
  await page.waitForURL(/settings/);
  await page.locator("#ai-h").waitFor();
  await page.locator("form#ai").getByRole("switch").first().click();
  await page.locator("form#ai").getByRole("button", { name: /save/i }).click();
  await said(page, /saved/i);
  await page.goto(exam);
  await btn(page, "Draft from notes").click();
  await sheet(page).getByLabel("Your material").fill("Minutes: we decided to keep all protein in buffer because the pH drifts.");
  await btn(sheet(page), "Draft questions").click();
  await page.getByRole("list", { name: "Drafts to review" }).getByText("Drafted by AI").waitFor();
  await btn(page, "Delete draft").click();
  await btn(page, "Delete").click();
  await said(page, "No draft waits for review.");
});

await step("exam: only an admin chooses the models; a private address is refused; the own model answers a test", async () => {
  const ben = await person("ben");
  await ben.page.reload();
  await tab(ben.page, "Models");
  await said(ben.page, "Group admins decide this.");
  check(await ben.page.getByRole("switch").count() === 0 && await btn(ben.page, "Delete exam").count() === 0, "a member sees admin controls");
  const ada = await person("ada");
  await ada.page.goto(exam);
  await tab(ada.page, "Models");
  const connect = async (label, url, model) => {
    await btn(ada.page, "Connect a model").click();
    const s = sheet(ada.page);
    await s.getByLabel("Name in your group").fill(label);
    await s.getByLabel("Web address").fill(url);
    await s.getByLabel("Model name at that address").fill(model);
    await s.getByLabel("Access key (if it needs one)").fill("walk-key-1");
    await btn(s, "Add model").click();
  };
  await expecting(ada, ["400 /endpoints"], async () => {
    await connect("Inside", "https://192.168.1.5/v1", "x");
    await said(ada.page, /can only reach public addresses/);
  });
  await btn(sheet(ada.page), "Cancel").click();
  await connect("New model", "https://models.example.org:8443/v1", "good-net");
  await said(ada.page, "Added. Test it, then allow it to see the questions.");
  await btn(ada.page, "Test").click();
  await said(ada.page, "It answers.");
  await connect("Broken model", "https://models.example.org:8443", "down-net");
  const broken = ada.page.getByRole("list", { name: "Models you connected" }).getByRole("listitem").filter({ hasText: "Broken model" });
  await btn(broken, "Test").click();
  await broken.getByText(/answered with an error \(500\)/).waitFor();
  for (const name of ["Agora's built-in AI, fast", "New model", "Broken model", "A model on our own server"]) {
    await ada.page.getByRole("switch", { name: new RegExp(name) }).click();
    await said(ada.page, `${name} may now see the questions.`);
  }
  await shot(ada, "exam-models");
});

async function run(me, model, label, ai) {
  const { page } = me;
  await tab(page, "Runs");
  await btn(page, "Run the exam").first().click();
  const s = sheet(page);
  await choose(page, "Model", model);
  if (label) await s.getByLabel("Name for this run (optional)").fill(label);
  if (ai) await s.getByLabel(/mark the written answers/).check();
  check(await btn(s, "Start").isDisabled(), "a run can start without agreeing");
  await s.getByLabel(/I agree that/).check();
  if (label === "Old model") await shot(me, "exam-start");
  await btn(s, "Start").click();
  await said(page, "Started. You get a notification when it is done.");
  await s.waitFor({ state: "hidden" });
}
const card = (page, label) => page.getByRole("list", { name: "Runs, newest first" }).locator("> li", { hasText: label });

await step("exam: three models take it, one is stopped by a member, a broken server ends in a plain reason", async () => {
  const ada = await person("ada");
  await ada.page.goto(exam);
  await run(ada, "Agora's built-in AI, fast", "Old model", true);
  await run(ada, "New model", "New model", true);
  await run(ada, "Broken model", "Broken model", false);
  await shot(ada, "exam-running");
  for (let i = 0; i < 5; i++) await helper("work");
  await card(ada.page, "Old model").getByText("Finished").waitFor();
  await card(ada.page, "New model").getByText("Finished").waitFor();
  await card(ada.page, "Broken model").getByText(/answered with an error \(500\)/).waitFor();
  await btn(card(ada.page, "Broken model"), "Continue").click();
  await card(ada.page, "Broken model").getByText("Waiting to start").waitFor();
  await btn(card(ada.page, "Broken model"), "Stop").click();
  await ada.page.getByRole("button", { name: /^(Stop|Yes)/ }).last().click();
  await card(ada.page, "Broken model").getByText("Cancelled").waitFor();
});

await step("exam: the notification opens the run; a mark can be corrected; the group's model is recorded", async () => {
  const ada = await person("ada");
  await ada.page.goto(`${WEB}/notifications`);
  await ada.page.getByText("Old model finished Buffer methods.").first().locator("xpath=ancestor::*[.//a[contains(@class,'inbox-hit')]][1]").locator("a.inbox-hit").click();
  await ada.page.waitForURL(/house-exam\/.+run=/);
  const c = card(ada.page, "Old model");
  await c.getByRole("radio", { name: "All answers" }).or(c.getByRole("button", { name: "All answers" })).first().waitFor();
  const buffer = c.getByRole("listitem").filter({ hasText: "Why do we keep the protein in a buffer?" });
  await buffer.getByText("marked by AI").waitFor();
  await btn(buffer, "Change mark").click();
  await btn(buffer, "Wrong").click();
  await buffer.getByText("(0%)").waitFor();
  await shot(ada, "exam-answers");
  await btn(c, "We use this one now").click();
  await c.getByText("the model you use now").waitFor();
});

await step("exam: the comparison gives a verdict", async () => {
  const ada = await person("ada");
  await tab(ada.page, "Compare");
  await said(ada.page, "Switch to New model");
  await said(ada.page, "Now right, was wrong");
  await shot(ada, "exam-compare");
});

await step("exam: own server: download, the real runner, upload, marks by people, a second member confirms", async () => {
  const ada = await person("ada");
  await tab(ada.page, "Models");
  const [file] = await Promise.all([ada.page.waitForEvent("download"), btn(ada.page, "Download questions").click()]);
  const bundle = join(TMP, "bundle.json"), out = join(TMP, "results.json"), junk = join(TMP, "junk.json");
  await file.saveAs(bundle);
  const text = readFileSync(bundle, "utf8");
  check(JSON.parse(text).items.length === 9, "the download does not hold all 9 questions");
  const log = (await exec("bash", [join(ROOT, "infra/exam-runner/run_exam.sh"), "--no-lock-egress", "--bundle", bundle, "--endpoint", MODEL, "--model", "good-local", "--out", out], { encoding: "utf8" })).stdout;
  check(/9 questions, 2 to grade by hand/.test(log), `the runner said: ${log}`);
  writeFileSync(junk, "{}");
  await ada.page.getByLabel("Results file").setInputFiles(junk);
  await said(ada.page, "This is not a results file.");
  await ada.page.getByLabel("Results file").setInputFiles(out);
  const c = card(ada.page, "good-local");
  await c.getByText("Needs your marks").waitFor();
  await c.getByText("2 answers wait for a mark").waitFor();
  await shot(ada, "exam-marking");
  for (const q of ["Why do we keep the protein in a buffer?", "Why do we thaw samples on ice?"]) {
    await btn(c.getByRole("listitem").filter({ hasText: q }), "Right").click();
    await c.getByText(q === "Why do we keep the protein in a buffer?" ? "1 answer waits for a mark" : "Finished").first().waitFor();
  }
  check(await btn(c, "Confirm these results").count() === 0, "the person who uploaded can confirm");
  await tab(ada.page, "Models");
  await expecting(ada, ["409 /runner-results"], async () => {
    await ada.page.getByLabel("Results file").setInputFiles(out);
    await said(ada.page, /already uploaded/);
  });
  const ben = await person("ben");
  await ben.page.goto(exam);
  await tab(ben.page, "Runs");
  await shot(ben, "exam-runs");
  await card(ben.page, "good-local").getByRole("button", { name: "Confirm these results" }).click();
  await btn(ben.page, "Yes, confirm").click();
  await card(ben.page, "good-local").getByText(/confirmed by/i).waitFor();
});

await step("exam: an outsider and a former member see nothing", async () => {
  const out = await person("out");
  await expecting(out, ["403 /houseexam/", "404 /houseexam/"], async () => {
    await out.page.goto(exam);
    await said(out.page, "You cannot open this exam");
    check(!/Buffer methods|plus/.test(await out.page.locator("main").innerText()), "an outsider reads the exam");
    await shot(out, "exam-outsider");
  });
  await out.page.goto(`${WEB}/house-exam`);
  await said(out.page, "No exam yet");
  await btn(out.page, "New exam").click();
  await said(out.page, "You need a group first");
});

await step("exam: take a question out, rename, remove a model, delete", async () => {
  const { page } = await person("ada");
  await page.goto(exam);
  await tab(page, /^Questions/);
  await btn(page.getByRole("listitem").filter({ hasText: "Why do we thaw samples on ice?" }), "Take out").click();
  await btn(page, "Take out").last().click();
  await said(page, "Taken out of future runs.");
  await tab(page, "Models");
  await btn(page, "Rename").click();
  await page.getByRole("textbox", { name: "New name" }).fill("Buffer methods 2");
  await btn(page, "Save").click();
  await page.getByRole("heading", { name: "Buffer methods 2" }).first().waitFor();
  const broken = page.getByRole("list", { name: "Models you connected" }).getByRole("listitem").filter({ hasText: "Broken model" });
  await btn(broken, "Remove").click();
  await btn(broken, "Remove").last().click();
  await broken.waitFor({ state: "detached" });
  await btn(page, "Delete exam").click();
  await btn(page, "Delete").click();
  await page.waitForURL(/\/house-exam$/);
  await said(page, "No exam yet");
});

// ================================================= Field Verdict =================================================
const QUESTIONS = ["How would you titrate a weak acid?", "How do you dry a hygroscopic salt?", "How do you quench a reaction?", "How do you store a Grignard reagent?"];

await step("verdict: someone without confirmed papers learns how to take part", async () => {
  const ada = await person("ada");
  await ada.page.goto(`${WEB}/field-verdict`);
  await said(ada.page, "Judging is for practitioners");
  await tab(ada.page, "Rankings");
  await said(ada.page, "No ranking yet");
  await tab(ada.page, "My questions");
  await said(ada.page, "You can add questions once Agora has confirmed a paper of yours");
});

async function addQuestion(page, text, decoy) {
  await btn(page, "Add a question").first().click();
  const s = sheet(page);
  await s.getByLabel("Your question").fill(text);
  if (decoy) { await s.getByLabel(/attention check/).check(); await s.getByLabel("A clearly wrong answer").fill(decoy); }
  await btn(s, "Add question").click();
  await s.waitFor({ state: "hidden" });
  await page.getByRole("list", { name: "My questions" }).getByText(text).waitFor();
}

await step("verdict: a practitioner adds questions and an attention check", async () => {
  const author = await person("author");
  await expecting(author, ["404 /matchup"], async () => {
    await author.page.goto(`${WEB}/field-verdict`);
    await said(author.page, "Nothing left to judge here");
  });
  await tab(author.page, "My questions");
  for (const q of QUESTIONS) await addQuestion(author.page, q);
  await addQuestion(author.page, "What is the pH of pure water at room temperature?", "About 2, it is a strong acid.");
  await shot(author, "verdict-questions");
});

await step("verdict staff: models are added, terms corrected, answers collected by the worker", async () => {
  const staff = await person("staff", "admin");
  const { page } = staff;
  await page.goto(`${WEB}/feature-queues?tab=fieldverdict`);
  await said(page, "No model takes part yet.");
  const add = async (name, maker, through) => {
    await btn(page, "Add a model").click();
    const s = sheet(page);
    await s.getByLabel(/^Model name|^Name/).first().fill(name);
    await s.getByLabel(/^Maker/).first().fill(maker);
    await s.getByLabel("Runs through").selectOption({ label: through }).catch(() => choose(page, /Runs through/, through));
    await s.getByLabel(/keep|train/i).first().selectOption("no").catch(() => choose(page, /keep|train/i, /^No/));
    await btn(s, "Add").click();
    await s.waitFor({ state: "hidden" });
    await page.getByRole("list", { name: "Models compared" }).getByText(name).waitFor();
  };
  await add("Claude Quick", "Anthropic", "Agora's AI, fast");
  await add("Middle One", "Beta Co", "Agora's AI, standard");
  await add("Deep One", "Gamma Labs", "Agora's AI, most careful");
  await shot(staff, "verdict-staff");
  await btn(page, "Collect answers for chemistry").click();
  await btn(sheet(page), "Collect").click();
  await said(page, "15 answers are being collected in the background.");
  await helper("work");
  await page.reload();
  await said(page, /15 answers/);
});

let hidden = 0;
/** Judge until nothing is left: longer answer wins, a check question is seen through. */
async function judge(me, max = 40) {
  const { page } = me;
  await page.goto(`${WEB}/field-verdict`);
  for (let n = 0; n < max; n++) {
    await page.getByText("Nothing left to judge here").or(page.getByRole("article", { name: "Answer A" })).first().waitFor();
    if (await page.getByText("Nothing left to judge here").count()) return n;
    const [q, a, b] = [await page.locator("section[aria-labelledby=mu-q]").innerText(), await page.getByRole("article", { name: "Answer A" }).innerText(), await page.getByRole("article", { name: "Answer B" }).innerText()];
    const text = await page.locator("main").innerText();
    check(!/Claude|Anthropic|Beta Co|Gamma Labs|Middle One|Deep One|attention check/i.test(text), "the judge can see which model answered, or that it is a check");
    if (/name hidden/.test(a + b)) hidden++;
    if (n === 0 && me.key === "j1") await shot(me, "verdict-judge");
    await btn(page, /strong acid/.test(a) ? "B is better" : /strong acid/.test(b) ? "A is better" : a.length > b.length ? "A is better" : "B is better").click();
    await page.waitForFunction((old) => { const el = document.querySelector("section[aria-labelledby=mu-q]"); return !el || el.parentElement.innerText !== old; },
      await page.locator("section[aria-labelledby=mu-q]").evaluate((el) => el.parentElement.innerText).catch(() => "")).catch(() => undefined);
    void q;
  }
  return max;
}

await step("verdict: three judges vote blind; one of them has a tie to a maker", async () => {
  const j3 = await person("j3");
  await expecting(j3, ["404 /matchup"], async () => {
    await j3.page.goto(`${WEB}/field-verdict`);
    await tab(j3.page, "Conflicts");
    await choose(j3.page, "Maker", "Anthropic");
    await btn(j3.page, "I have a tie to this maker").click();
    await j3.page.getByRole("list", { name: "Your ties to makers" }).getByText("Anthropic").waitFor();
    await shot(j3, "verdict-conflicts");
    const n = await judge(j3);
    check(n === 6, `the judge with a conflict saw ${n} pairs instead of 6 (4 between the other two makers, 2 checks)`);
  });
  for (const k of ["j1", "j2"]) {
    const j = await person(k);
    await expecting(j, ["404 /matchup"], async () => {
      const n = await judge(j);
      check(n === 15, `${k} saw ${n} pairs instead of 15`);
    });
  }
  check(hidden > 0, "no answer that introduces itself was shown, so hiding names was not proven");
});

await step("verdict: the ranking appears after the daily update", async () => {
  await helper("work");
  await helper("age-boards");
  await helper("work");
  const j1 = await person("j1");
  await expecting(j1, ["404 /matchup"], async () => { await j1.page.goto(`${WEB}/field-verdict`); await tab(j1.page, "Rankings"); await said(j1.page, /blind votes from 3 practitioners/); });
  const rows = j1.page.getByRole("table").getByRole("row");
  check(await rows.count() === 3, `${await rows.count() - 1} models ranked instead of 2`);
  await said(j1.page, "Not ranked yet, too few votes: Claude Quick.");  // only two judges may judge its maker
  await shot(j1, "verdict-ranking");
});

await step("verdict: two objections pause a question; its owner is told, retires it and deletes another", async () => {
  const j1 = await person("j1");
  await expecting(j1, ["404 /matchup"], async () => {
    await j1.page.goto(`${WEB}/field-verdict`);
    await tab(j1.page, "My questions");
    await addQuestion(j1.page, "What did Dr Smith from room 12 do wrong?");
  });
  const staff = await person("staff");
  await staff.page.goto(`${WEB}/feature-queues?tab=fieldverdict`);
  await btn(staff.page, "Collect answers for chemistry").click();
  await btn(sheet(staff.page), "Collect").click();
  await said(staff.page, /3 answers are being collected/);
  await helper("work");
  for (const k of ["j2", "author"]) {
    const j = await person(k);
    await expecting(j, ["404 /matchup"], async () => {
      await j.page.goto(`${WEB}/field-verdict`);
      await said(j.page, "What did Dr Smith from room 12 do wrong?");
      await btn(j.page, "Skip or report").click();
      await btn(sheet(j.page), "It names or gives away a person").click();
      await said(j.page, "Thank you. If another judge agrees");
    });
  }
  await j1.page.goto(`${WEB}/notifications`);
  await j1.page.getByRole("link", { name: /One of your questions is paused/ }).first().click();
  await j1.page.waitForURL(/tab=questions/);
  await said(j1.page, "Paused by judges");
  await btn(j1.page, "Retire").click();
  await btn(j1.page, "Retire").last().click();
  await said(j1.page, "Ended");
  await btn(j1.page, "Delete").click();
  await btn(j1.page, "Delete").last().click();
  await said(j1.page, "You have not added a question yet.");
});

await step("verdict staff: pause a model; people without the role get no queue", async () => {
  const { page } = await person("staff");
  await page.goto(`${WEB}/feature-queues?tab=fieldverdict`);
  await btn(page, "Pause Claude Quick").click();
  await btn(sheet(page), "Pause").click();
  await btn(page, "Resume Claude Quick").waitFor();
  const ada = await person("ada");
  await ada.page.goto(`${WEB}/feature-queues?tab=fieldverdict`);
  await said(ada.page, "Staff only");
});

await browser.close();
const bad = results.filter((r) => !r.ok);
console.log(`\n${results.length - bad.length} of ${results.length} steps passed. Screenshots: ${SHOTS}`);
process.exit(bad.length);
