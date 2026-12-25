// Live walk of Forgetful Referee, Score and Traveling Analysis in a real browser against the REAL API on Postgres,
// with every program really run in a locked container (no mocks). All parties act through the screens; only people,
// groups and connections are seeded (ground.seed.py). Exit code = number of failed steps.
//
// How to run (needs Docker with python:3.12-alpine, a migrated Postgres, and the features on in a dev API):
//   export AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=all AGORA_DATABASE_URL=postgresql+psycopg://... PYTHONPATH=<repo>/services
//   export AGORA_NEUTRALGROUND_PROVIDER=container AGORA_TA_PACKAGE_DIR=<dir> AGORA_TA_DATA_DIR=<dir> AGORA_CORS_ORIGINS=<web origin>
//   (services) uvicorn agora.main:app --port 8112     (web) NEXT_PUBLIC_DEV_AUTH=1 NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_API_URL=<api> next dev -p 3112
//   GROUND_WEB_URL=http://localhost:3112 GROUND_API_URL=http://localhost:8112 GROUND_PY=services/.venv/bin/python node e2e/ground.live.mjs
// Optional: GROUND_SHOTS=<dir> saves screenshots at 1280 and 360 px; GROUND_ONLY=referee|score|traveling walks one feature.
// GROUND_NONE_API_URL: a second API on the same database with no provider set and a non-dev AGORA_ENV (it needs some way to
// accept these sign-ins), walked for the honest "not available" state. The browser is pointed at it, so one web app is enough.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const env = process.env;
const [WEB, API, PY] = [env.GROUND_WEB_URL, env.GROUND_API_URL, env.GROUND_PY];
if (!(WEB && API && PY)) {
  console.log("SKIP: set GROUND_WEB_URL, GROUND_API_URL and GROUND_PY (see the top of this file)");
  process.exit(0);
}
const { chromium } = createRequire(import.meta.url)("playwright");
const SEED = join(dirname(fileURLToPath(import.meta.url)), "ground.seed.py");
const helper = (...a) => JSON.parse(execFileSync(PY, [SEED, ...a], { encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] }).trim().split("\n").at(-1));
const RUN = Date.now().toString(36).slice(-6);
const { users, groups } = helper("seed", RUN);
const RAIN = `Rain Models ${RUN}`, STATION = `Station Keepers ${RUN}`;
if (env.GROUND_SHOTS) mkdirSync(env.GROUND_SHOTS, { recursive: true });

const results = [];
const check = (ok, why) => { if (!ok) throw new Error(why); };
const browser = await chromium.launch();
const MINE = /\/v1\/(referee|score|travelinganalysis)\b/;
let expected = []; // "<status> <part of the url>" a step provokes on purpose

async function step(name, fn) {
  expected = [];
  const before = problems.length;
  let why = null;
  try {
    await fn();
  } catch (e) {
    why = String(e?.message ?? e).replace(/\u001b\[\d+m/g, "").split("\n").slice(0, 4).join(" | ");
  }
  const fresh = problems.slice(before).filter((p) => !expected.some((x) => p.includes(x)));
  if (!why && fresh.length) why = fresh.join(" ; ");
  results.push({ name, ok: !why });
  console.log(`${why ? "FAIL" : "PASS"} ${name}${why ? `: ${why}` : ""}`);
}

const problems = [];
async function person(key, api = API) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true, permissions: ["clipboard-read", "clipboard-write"] });
  const page = await context.newPage();
  page.setDefaultTimeout(25_000);
  page.on("pageerror", (e) => problems.push(`[${key}] page error: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) problems.push(`[${key}] console: ${m.text().slice(0, 300)}`); });
  page.on("response", (r) => {
    const s = r.status(), u = r.url();
    if (s >= 500 || (s >= 400 && MINE.test(u))) problems.push(`[${key}] ${s} ${r.request().method()} ${u.replace(/^https?:\/\/[^/]+/, "")}`);
  });
  if (api !== API) await context.route(`${API}/**`, (r) => r.continue({ url: r.request().url().replace(API, api) }));
  await page.goto(`${WEB}/signin`);
  await page.fill("#dev-user", users[key]);
  await page.locator("form.card button[type=submit]").click();
  await page.waitForURL(/\/(onboarding|home)/);
  if (page.url().includes("/onboarding")) {
    await page.getByRole("button", { name: /finish this later/i }).click();
    await page.waitForURL(/\/home/);
  }
  const me = {
    key, page, context,
    go: (path) => page.goto(WEB + path),
    btn: (name, scope = page) => scope.getByRole("button", { name, exact: typeof name === "string" }),
    async yes(label, yes) { await me.btn(label).first().click(); await me.btn(yes).first().click(); },
    async pick(label, option) {
      await page.getByRole("combobox", { name: label }).last().click();
      await page.getByRole("option", { name: option }).click();
    },
    see: (text) => page.getByText(text).first().waitFor(),
    async api(method, path, body) {
      const r = await fetch(`${API}/v1${path}`, { method, headers: { Authorization: `Bearer dev:${users[key]}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
      return { status: r.status, body: await r.json().catch(() => null) };
    },
    async shot(name) {
      if (!env.GROUND_SHOTS) return;
      for (const width of [1280, 360]) {
        await page.setViewportSize({ width, height: 900 });
        await page.waitForTimeout(350);
        const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (over > 1) problems.push(`[${key}] ${name}: the page is ${over}px too wide at ${width}px`);
        await page.screenshot({ path: join(env.GROUND_SHOTS, `${name}-${width}.png`), fullPage: true });
      }
      await page.setViewportSize({ width: 1280, height: 900 });
    },
  };
  return me;
}
const idOf = (page) => new URL(page.url()).pathname.split("/").at(-1);
const onDetail = (page, slug) => page.waitForURL(new RegExp(`/${slug}/[^/?]+$`));
const file = (name, text) => ({ name, mimeType: "text/plain", buffer: Buffer.from(text) });
/** Opens the newest notification with this title, as somebody would who only gets told. */
async function fromBell(m, title, slug) {
  await m.go("/notifications");
  await m.page.getByRole("link", { name: title }).first().click();
  await onDetail(m.page, slug);
}

const P = {};
for (const k of Object.keys(users)) P[k] = await person(k);
const { ada, alan, ana, bea, ben, cy, dee } = P;
const only = (x) => !env.GROUND_ONLY || env.GROUND_ONLY === x;

// ---- Forgetful Referee -----------------------------------------------------------------------------------------
async function refereeWalk() {
  let id = "";
  await step("referee: a bad question is refused in plain words", async () => {
    await ada.go("/forgetful-referee");
    await ada.shot("referee-empty");
    await ada.page.getByRole("tab", { name: "New check" }).click();
    await ada.pick("The other side", "Bea Station");
    await ada.page.getByLabel("Question 1").fill("What is the first word of your plan?");
    await ada.btn("Propose this check").click();
    await ada.see("Please change the marked questions.");
    await ada.shot("referee-new-refused");
  });
  await step("referee: two people agree the questions (with one change)", async () => {
    await ada.page.getByLabel("Question 1").fill("Do our two project plans overlap?");
    await ada.page.getByLabel(/What is this for/).fill("Before we tell each other more");
    await ada.btn("Propose this check").click();
    await onDetail(ada.page, "forgetful-referee");
    id = idOf(ada.page);
    await ada.see("Waiting for Bea Station");
    await fromBell(bea, "Someone proposes a Forgetful Referee check", "forgetful-referee");
    await bea.see("Your turn: do you agree to these questions?");
    await bea.shot("referee-agree");
    await bea.btn("Suggest other questions").click();
    await bea.btn("Add a question").click();
    await bea.page.getByRole("textbox", { name: "Question 2" }).fill("Are the two field sites the same?");
    await bea.btn("Suggest these").click();
    await bea.see("Waiting for Ada Rain");
    await ada.go(`/forgetful-referee/${id}`);
    await ada.see("Are the two field sites the same?");
    await ada.btn("Agree to these questions").click();
    await ada.see("Your turn: add your private text");
  });
  const A = "We measure rainfall with tipping bucket gauges in alpine valleys and model extreme precipitation with neural networks";
  await step("referee: both texts, a real container run, answers for both, texts erased", async () => {
    await ada.page.getByLabel(/^Private text for/).fill(A);
    await ada.shot("referee-text");
    await ada.yes("Send my text", "Yes, send it");
    await ada.see("Your text is stored encrypted");
    await fromBell(bea, "The referee is waiting for your side's text", "forgetful-referee");
    check(!(await bea.page.content()).includes("tipping bucket"), "the other side's text is on the page");
    await bea.page.getByLabel(/^Private text for/).fill(`${A} near the northern lakes`);
    await bea.yes("Send my text", "Yes, send it");
    await bea.see("The referee's answers");
    await bea.shot("referee-answers");
    await fromBell(ada, "The Forgetful Referee answered", "forgetful-referee");
    await ada.see("Both texts were erased on");
    const s = (await ada.api("GET", `/referee/sessions/${id}`)).body;
    check(s.runner === "ground-matcher" && s.output_valid === true, `runner ${s.runner}, valid ${s.output_valid}`);
    check(s.answers.q1 === "yes", `the texts overlap, the referee said ${s.answers.q1}`);
    await ada.page.getByText("History").click();
    await ada.page.getByText("erased both texts").waitFor();
    await ada.shot("referee-answers-ada");
  });
  await step("referee: asking again at once is refused; an outsider sees nothing", async () => {
    expected = ["429", `404 GET /v1/referee/sessions/${id}`];
    await ada.go("/forgetful-referee");
    await ada.see("With Bea Station");
    await ada.shot("referee-list");
    await ada.page.getByRole("tab", { name: "New check" }).click();
    await ada.pick("The other side", "Bea Station");
    await ada.page.getByLabel("Question 1").fill("Do our budgets overlap?");
    await ada.btn("Propose this check").click();
    await ada.page.locator(".alert-error").first().waitFor();
    await ada.shot("referee-cooldown");
    await cy.go(`/forgetful-referee/${id}`);
    await cy.see(/not found/i);
    await cy.shot("referee-outsider");
  });
  await step("referee: a group takes part; its members only watch; cancelling erases", async () => {
    await cy.go("/forgetful-referee");
    await cy.page.getByRole("tab", { name: "New check" }).click();
    await cy.page.getByText("A group", { exact: true }).click();
    await cy.page.getByPlaceholder("Search groups by name").fill(RAIN);
    await cy.btn("Search").click();
    await cy.btn(`Choose ${RAIN}`).click();
    await cy.page.getByLabel("Question 1").fill("Are our datasets similar?");
    await cy.btn("Propose this check").click();
    await onDetail(cy.page, "forgetful-referee");
    const gid = idOf(cy.page);
    await ana.go(`/forgetful-referee/${gid}`);
    await ana.see("Only an admin of your group can agree or change them.");
    check(!(await ana.btn("Cancel this check").count()), "a plain member can cancel");
    await alan.go(`/forgetful-referee/${gid}`);
    await alan.btn("Agree to these questions").click();
    await alan.see("Your turn: add your private text");
    await alan.page.getByLabel(/^Private text for/).fill("Our dataset holds station readings from two decades of rain");
    await alan.yes("Send my text", "Yes, send it");
    await alan.see("Waiting for Cy Outside");
    await cy.go(`/forgetful-referee/${gid}`);
    await cy.yes("Cancel this check", "Yes, cancel it");
    await cy.see("This check was cancelled");
    await cy.shot("referee-cancelled");
    await alan.go(`/forgetful-referee/${gid}`);
    await alan.see("Any text that had been added was erased.");
  });
  await step("referee: a private group is reached by its link, and a check that runs out of time ends", async () => {
    await dee.go("/forgetful-referee");
    await dee.page.getByRole("tab", { name: "New check" }).click();
    await dee.page.getByText("Is your group private?").click();
    await dee.btn(/^Copy link for/).click();
    const link = await dee.page.evaluate(() => navigator.clipboard.readText());
    check(link.includes(`with=group:${groups.vault}`), `odd link ${link}`);
    await bea.page.goto(link);
    await bea.see("The group that sent you the link");
    check(!(await bea.page.content()).includes("Quiet Vault"), "the private group's name is shown before it agreed");
    await bea.page.getByLabel("Question 1").fill("Do our methods overlap?");
    await bea.btn("Propose this check").click();
    await onDetail(bea.page, "forgetful-referee");
    await bea.see("Waiting for a private group");
    const gid = idOf(bea.page);
    helper("overdue", "referee_sessions", gid);
    await dee.go(`/forgetful-referee/${gid}`);
    await dee.see("This check ran out of time");
  });
}

// ---- Score -----------------------------------------------------------------------------------------------------
const SCORER = (body) => `import os, sys\n${body}\n`;
const GOOD = SCORER(`from share import share
rows = [l.split(",") for l in open(os.path.join(sys.argv[1], "stations.csv"))][1:]
here = os.path.dirname(os.path.abspath(__file__))
limit = float(open(os.path.join(here, "model.txt")).read())
ok = sum((float(a) > limit) == (b.strip() == "1") for _, a, b in rows)
print('{"accuracy": %s, "stations": %d}' % (share(ok, len(rows)), len(rows)))`);
const DATA = "station,rain,wet\n" + Array.from({ length: 40 }, (_, i) => `s${i},${i},${i > 18 ? 1 : 0}`).join("\n") + "\n";

async function proposeScore(m, title, who, visibility) {
  await m.go("/score");
  await m.page.getByRole("tab", { name: "New score" }).click();
  await m.pick("Your group", RAIN);
  await m.page.getByPlaceholder("Search groups by name").fill(STATION);
  await m.btn("Search").click();
  await m.btn(`Choose ${STATION}`).click();
  await m.page.getByLabel("Title").fill(title);
  await m.page.getByLabel(/^What is measured/).fill("Share of stations predicted right\nNumber of stations");
  await m.page.getByLabel("Name", { exact: true }).fill("Accuracy");
  await m.btn("Add a number").click();
  const second = m.page.getByRole("group", { name: "Number 2", exact: true });
  await second.getByLabel("Name").fill("Stations");
  await second.getByLabel("Highest").fill("1000");
  await second.getByRole("combobox").click();
  await m.page.getByRole("option", { name: "Whole number" }).click();
  if (visibility === "public") await m.page.getByText("Anyone", { exact: true }).click();
  await m.shot(`score-new-${who}`);
  await m.btn("Propose this score").click();
  await onDetail(m.page, "score");
  return idOf(m.page);
}
async function addFiles(m, id, files) {
  await m.go(`/score/${id}`);
  const change = m.page.getByText("Change our files");
  await m.page.getByText(/^(Your turn: add your files|Both groups are ready|Waiting for)/).first().waitFor();
  await m.page.locator("#sc-files, summary:has-text('Change our files')").first().waitFor();
  if (await change.count()) await change.click();
  await m.page.setInputFiles("#sc-files", files);
  await m.btn("Upload these files").click();
}

async function scoreWalk() {
  let id = "";
  await step("score: a member suggests it, their admin agrees, only then the other group hears", async () => {
    await ana.go("/score");
    await ana.shot("score-empty");
    id = await proposeScore(ana, "Rain model on last year's stations", "member", "public");
    await ana.see("Your group has not agreed yet");
    check(!(await bea.api("GET", "/score/proposals")).body.length, "the other group already sees it");
    await fromBell(ada, "A member wants your group to propose a score", "score");
    await ada.btn("Agree for our group").click();
    await ada.see(`Waiting for ${STATION}`);
    await fromBell(bea, "Another group proposes a score", "score");
    await bea.shot("score-agree");
    await bea.btn("Agree for our group").click();
    await bea.see("Your turn: add your files");
  });
  await step("score: files are checked, and the other side only learns ready or not", async () => {
    await addFiles(bea, id, [file("stations.csv", DATA)]);
    await bea.see("Your files are in.");
    await ada.go(`/score/${id}`);
    await ada.see(`${STATION} is ready.`);
    check(!(await ada.page.content()).includes("stations.csv"), "the other side's file name is shown");
    await addFiles(ada, id, [file("model.txt", "18.5")]);
    await ada.see("One file must be called score.py");
    await ada.shot("score-files");
    await addFiles(ada, id, [file("model.txt", "18.5"), file("score.py", SCORER("print(open(os.path.join(sys.argv[1], 'stations.csv')).read())"))]);
    await ada.see("Both groups are ready");
    await ada.shot("score-ready");
    await ben.go(`/score/${id}`);
    await ben.see("Only an admin of your group can do this step.");
  });
  await step("score: a program that prints the data is stopped inside the container", async () => {
    expected = [`409 POST /v1/score/proposals/${id}/run`];
    await ada.yes("Run the score", "Yes, run it");
    await ada.see("The last run gave no usable numbers.");
    check(!(await ada.page.content()).includes("station,rain"), "the data is on the page");
    await ada.shot("score-run-failed");
  });
  await step("score: corrected program, real run, both sign, public link, room wiped", async () => {
    await addFiles(ada, id, [file("model.txt", "18.5"), file("score.py", GOOD), file("share.py", "def share(a, b):\n    return a / b\n")]);
    await ada.page.getByText("Uploading").waitFor({ state: "detached" });
    await ada.see("Both groups are ready");
    await ada.yes("Run the score", "Yes, run it");
    await ada.see("Your turn: sign to open the numbers");
    const held = (await ada.api("GET", `/score/proposals/${id}`)).body;
    check(held.sheet === null && held.sheet_sha256, "the numbers are out before both groups signed");
    await ada.shot("score-sign");
    await ada.yes("Sign for our group", "Yes, sign");
    await ada.see("You signed. Waiting for");
    await fromBell(bea, "The other group signed the score sheet; it is waiting for yours", "score");
    await bea.yes("Sign for our group", "Yes, sign");
    await bea.see("Signed score sheet");
    await bea.see("Both groups' files were erased");
    await bea.shot("score-signed");
    const p = (await bea.api("GET", `/score/proposals/${id}`)).body;
    check(p.sheet.accuracy === 1 && p.sheet.stations === 40, `wrong numbers ${JSON.stringify(p.sheet)}`);
    expected = [`404 GET /v1/score/proposals/${id}`];
    await cy.go(`/score/${id}`);
    await cy.see("Two groups agreed on these numbers before the test");
    await cy.shot("score-public");
    await ana.go("/score");
    await ana.shot("score-list");
  });
  await step("score: stopping an open score erases the room; both see a plain ending", async () => {
    const sid = await proposeScore(ada, "Second try to stop", "admin", "parties");
    await bea.go(`/score/${sid}`);
    await bea.btn("Agree for our group").click();
    await addFiles(bea, sid, [file("stations.csv", DATA)]);
    await bea.see("Your files are in.");
    await bea.yes("Stop this score", "Yes, end it");
    await bea.see("This score is over");
    await bea.shot("score-stopped");
    await ada.go(`/score/${sid}`);
    await ada.see("This score is over");
    await ada.go("/score");
    const row = ada.page.getByRole("link", { name: /Second try to stop/ });
    await row.waitFor();
    check(!/Signed/.test(await row.innerText()), "a stopped score is listed as signed");
  });
  await step("score: the other group declines; an outsider sees nothing", async () => {
    const sid = await proposeScore(ada, "Third one to decline", "third", "parties");
    await bea.go(`/score/${sid}`);
    await bea.yes("Decline", "Yes, end it");
    await bea.see("One side said no. Nothing was run.");
    expected = ["404 GET /v1/score/"];
    await cy.go(`/score/${sid}`);
    await cy.see(/not found/i);
  });
}

// ---- Traveling Analysis ----------------------------------------------------------------------------------------
const PEOPLE = "region,score\n" + ["north", "south", "west"].flatMap((r, k) => Array.from({ length: [30, 20, 3][k] }, (_, i) => `${r},${(i % 5) + k}`)).join("\n") + "\n";
const MAIN = `import csv, json, os, sys
from collections import defaultdict
from helpers import mean
by = defaultdict(list)
for r in csv.DictReader(open(os.path.join(sys.argv[1], "readers.csv"))):
    by[r["region"]].append(float(r["score"]))
print(json.dumps({"columns": ["region", "people", "mean_score"], "rows": [[k, len(v), mean(v)] for k, v in sorted(by.items())]}))
`;

async function sendCode(m, title, main) {
  await m.go("/traveling-analysis");
  await m.page.getByRole("tab", { name: "Send code" }).click();
  await m.pick("Data to work on", new RegExp(`Reader survey ${RUN}`));
  await m.page.getByLabel("Title").fill(title);
  await m.page.getByLabel(/^What you want to find out/).fill("Do readers in the north score higher?");
  await m.page.setInputFiles("#ta-files", [file("main.py", main), file("helpers.py", "def mean(xs):\n    return sum(xs) / len(xs)\n")]);
  await m.pick("Which file starts the analysis?", "main.py");
  await m.page.getByLabel("Column name").first().fill("Region");
  await m.btn("Add a column").click();
  await m.page.getByLabel("Column name").nth(2).fill("Mean score");
  await m.shot("traveling-new");
  await m.btn("Send this analysis").click();
  await onDetail(m.page, "traveling-analysis");
  return idOf(m.page);
}
async function approveCode(m, id) {
  await m.go(`/traveling-analysis/${id}`);
  await m.see("Your turn: may this code run next to your data?");
  await m.page.getByText(/^import (csv|os)/).first().waitFor();
  await m.page.getByLabel("Hide rows with fewer records than").fill("5");
  await m.page.getByLabel("I read all of the code below").check();
}

async function travelingWalk() {
  let id = "";
  await step("traveling: a group offers data; outsiders see only its description", async () => {
    await ada.go("/traveling-analysis");
    await ada.shot("traveling-empty");
    await ada.page.getByRole("tab", { name: "Our data" }).click();
    await ada.btn("Offer data").first().click();
    await ada.page.getByLabel("Title").fill(`Reader survey ${RUN}`);
    await ada.page.getByLabel(/^What is in it/).fill("readers.csv with the columns region (north, south, west) and score (0 to 6)");
    await ada.btn("Save").click();
    await ada.page.getByLabel(/^Add files/).setInputFiles([file("readers.csv", PEOPLE)]);
    await ada.see("Offered to others");
    await ada.shot("traveling-data");
    const seen = (await cy.api("GET", "/travelinganalysis/datasets")).body.find((d) => d.title.includes(RUN));
    check(seen && !("files" in seen), "an outsider sees the file list");
  });
  await step("traveling: an outsider sends code; an admin reads and approves it", async () => {
    id = await sendCode(cy, "Average score by region", MAIN);
    await cy.see(`Waiting for ${RAIN}`);
    await cy.shot("traveling-sent");
    await fromBell(alan, "An analysis wants to run on your data", "traveling-analysis");
    await approveCode(alan, id);
    await alan.shot("traveling-review");
    await alan.page.getByLabel(/^Note to/).fill("Fine with us.");
    await alan.btn("Approve this code").click();
    await alan.see("Your turn: run the code");
    await ana.go(`/traveling-analysis/${id}`);
    await ana.see("An admin of your group can run it");
    check(!(await ana.btn("Run it now").count()), "a plain member can run it");
  });
  await step("traveling: a real container run; the sender learns nothing before release", async () => {
    await alan.btn("Run it now").click();
    await alan.see("Your turn: may Cy Outside have this table?");
    await alan.shot("traveling-release");
    await cy.go(`/traveling-analysis/${id}`);
    await cy.see("approved your code");
    const p = (await cy.api("GET", `/travelinganalysis/packages/${id}`)).body;
    check(p.status === "approved" && !p.results.length, "the sender can tell that it ran");
    await alan.yes("Release this table", "Yes, release");
    await alan.see("Checked and released by");
    await fromBell(cy, "Your analysis result is ready", "traveling-analysis");
    await cy.see("Results table").catch(() => cy.page.getByRole("region", { name: "Results table" }).waitFor());
    await cy.shot("traveling-result");
    const r = (await cy.api("GET", `/travelinganalysis/packages/${id}`)).body.results[0];
    check(JSON.stringify(r.rows) === JSON.stringify([["north", 30, 2], ["south", 20, 3], ["west", null, null]]), `wrong table ${JSON.stringify(r.rows)}`);
    const download = cy.page.waitForEvent("download");
    await cy.btn(/download|save/i).first().click();
    check((await download).suggestedFilename().endsWith(".csv"), "no csv file");
  });
  await step("traveling: a program that prints rows of data is blocked, and closing ends it for both", async () => {
    const sid = await sendCode(cy, "Everything please", `import os, sys, json\nprint(json.dumps({"columns": ["all"], "rows": [[open(os.path.join(sys.argv[1], "readers.csv")).read()]]}))\n`);
    await approveCode(alan, sid);
    await alan.btn("Approve this code").click();
    await alan.btn("Run it now").click();
    await alan.see("The last run was blocked. Run it again?");
    check(!(await alan.page.content()).includes("north,0"), "raw rows are on the page");
    await alan.shot("traveling-blocked");
    await alan.yes("Close this request", "Yes, end it");
    await alan.see("This request is over");
    await cy.go(`/traveling-analysis/${sid}`);
    await cy.see("The data's group closed it.");
    await cy.shot("traveling-closed");
    await cy.go("/traveling-analysis");
    await cy.shot("traveling-list");
  });
  await step("traveling: declining, taking back, and an outsider who sees nothing", async () => {
    const a = await sendCode(cy, "One to decline", MAIN);
    await ada.go(`/traveling-analysis/${a}`);
    await ada.yes("Decline", "Yes, decline");
    await ada.see("The code was deleted and never ran.");
    const b = await sendCode(cy, "One to take back", MAIN);
    await cy.yes("Take it back", "Yes, end it");
    await cy.see("The sender took it back.");
    expected = [`404 GET /v1/travelinganalysis/packages/${b}`];
    await bea.go(`/traveling-analysis/${b}`);
    await bea.see(/not found/i);
  });
}

async function noProviderWalk() {
  for (const [slug, tab, forbidden] of [["forgetful-referee", "New check", "Propose this check"], ["score", "New score", "Propose this score"], ["traveling-analysis", "Send code", "Send this analysis"]]) {
    await step(`${slug}: without a sealed place it says so and offers no form`, async () => {
      const m = await person("ada", env.GROUND_NONE_API_URL);
      await m.go(`/${slug}`);
      await m.see("Not available on this server yet");
      await m.page.getByRole("tab", { name: tab }).click();
      check(!(await m.btn(forbidden).count()), "a form is offered anyway");
      await m.shot(`${slug}-none`);
      await m.context.close();
    });
  }
}

if (only("referee")) await refereeWalk();
if (only("score")) await scoreWalk();
if (only("traveling")) await travelingWalk();
if (env.GROUND_NONE_API_URL) await noProviderWalk();
await browser.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed} of ${results.length} steps passed`);
process.exit(failed);
