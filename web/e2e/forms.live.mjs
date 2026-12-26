// Live check of the registry screens fixed after the review of 736d350 (LIVE-06x): opens each screen in Chromium as a
// signed-in Keycloak member against the REAL API (fresh database, feature flags on) and submits its main form once,
// asserting a 2xx from the API; group-scoped lists that used to 422 must load. Launch-aware: the server's GET
// /v1/features decides; a screen whose module is switched off is not submitted (that would only test a 404) but must
// show "Not available yet" and must not be linked; nothing off is counted as a pass of its form. Also checks the
// age gate (a member who has not confirmed gets 403 on group create) and group join requests. Run by scripts/live_forms.sh; skipped (exit 0)
// without its env vars. The exit code is the number of failed steps.
//   AGORA_LIVE_WEB_URL, AGORA_LIVE_API_URL, AGORA_LIVE_KEYCLOAK_URL, AGORA_LIVE_WEB_PASSWORD
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const env = process.env;
const WEB = env.AGORA_LIVE_WEB_URL;
const API = env.AGORA_LIVE_API_URL;
const KC = env.AGORA_LIVE_KEYCLOAK_URL;
const PASSWORD = env.AGORA_LIVE_WEB_PASSWORD;
// Overridable so a deployment can use fresh members per run (infra/deploy/test-server/e2e.sh).
const ADA_U = env.AGORA_LIVE_ADA || "weblive-ada";
const BEA_U = env.AGORA_LIVE_BEA || "weblive-bea";
const CY_U = env.AGORA_LIVE_CY || "forms-cy";
if (!(WEB && API && KC && PASSWORD)) {
  console.log("SKIP: needs the live-local harness (scripts/live_forms.sh)");
  process.exit(0);
}
const { chromium } = require("playwright");
const RUN = Date.now().toString(36).slice(-5);
const results = [];

async function step(name, fn) {
  try {
    await fn();
    results.push({ name, ok: true });
    console.log(`PASS ${name}`);
  } catch (e) {
    results.push({ name, ok: false, why: String(e?.message ?? e).split("\n")[0] });
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 3).join(" | ")}`);
  }
}
const check = (c, m) => { if (!c) throw new Error(m); };
let FEATURES = null;  // GET /v1/features for ada: { modules: { name: channel } }
const offChecked = new Set();
/** A switched-off screen opened directly: the route guard shows "Not available yet" and nothing links to it. (The API
 * side, 404 for every route of an off module, is tested in services/tests/release and by the sweep walk.) */
async function offScreen(m, slug) {
  const { page } = m;
  await page.goto(`${WEB}/${slug}`);
  await page.getByRole("heading", { name: "Not available yet" }).waitFor({ timeout: 20000 });
  check((await page.locator(`a[href="/${slug}"]`).count()) === 0, `/${slug} is linked on the page while its module is off`);
}

async function member(browser, username) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`  [${username}] page error: ${e.message}`));
  return { context, page, username };
}

async function apiAs(page, method, path, body) {
  return page.evaluate(async ({ api, method, path, body }) => {
    const s = JSON.parse(sessionStorage.getItem("agora.session") || "null");
    const r = await fetch(`${api}/v1${path}`, { method, headers: { Authorization: `Bearer ${s?.accessToken}`,
      "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, body: await r.json().catch(() => null) };
  }, { api: API, method, path, body });
}

/** Keycloak sign-in; `beforeAdult` runs while the age question is on screen (the member has not confirmed yet). */
async function signIn(m, beforeAdult) {
  const { page } = m;
  await page.goto(`${WEB}/signin`);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL((u) => u.href.startsWith(KC), { timeout: 20000 });
  await page.fill("#username", m.username);
  await page.fill("#password", PASSWORD);
  await page.click("#kc-login");
  await page.getByText("One quick check").waitFor({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  if (beforeAdult) await beforeAdult();
  await page.getByLabel("Date of birth").fill("1990-04-12");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding|\/home|\/discover/, { timeout: 20000 });
  const steps = [
    ["basics", { display_name: `${m.username} ${RUN}`, bio: "Researcher testing the forms." }],
    ["research", { fields: ["Ecology"], methods: ["Bayesian inference"], topics: ["soil fungi"] }],
    ["goals", { career_stage: "postdoc", goals: ["collaborator"] }],
    ["open", { open_questions: ["How do fungal networks respond to drought?"] }],
  ];
  for (const [s, data] of steps) {
    const r = await apiAs(page, "PUT", "/profile/onboarding", { step: s, data });
    check(r.status < 300, `onboarding ${s}: ${r.status} ${JSON.stringify(r.body)}`);
  }
  m.id = (await apiAs(page, "GET", "/account/me")).body.user_id;
}

/** Picks an option of a kit Select (role=combobox button + listbox; the app has no native <select>): by value or by
 * visible label. The options may still be loading when the list opens, so it waits for the one asked for. */
async function chooseIn(page, combo, v) {
  await combo.click();
  const list = page.locator(`[id="${await combo.getAttribute("aria-controls")}"]`);
  const opt = list.locator(`[role=option][data-value="${String(v)}"]`).or(list.getByRole("option", { name: String(v), exact: true }));
  await opt.first().waitFor({ timeout: 15000 });
  await opt.first().click();
}
/** The group picker of a registry screen (a kit Select, #group-picker). */
const pickGroup = (page, group) => chooseIn(page, page.locator("#group-picker"), group);

/** Open a registry screen, pick the group, fill and submit one create form; the API must answer 2xx. */
async function submit(m, { slug, path = slug, form, group, values = {}, files = {}, click = [], method = "POST" }) {
  const { page } = m;
  await page.goto(`${WEB}/${path}`);
  await page.getByRole("heading", { level: 1 }).waitFor({ timeout: 20000 });
  if (group) await pickGroup(page, group);
  let f = page.getByRole("form", { name: form });
  if (!(await f.isVisible().catch(() => false))) {
    await page.getByRole("button", { name: form, exact: true }).first().click();
    f = page.getByRole("form", { name: form });
  }
  await f.waitFor({ timeout: 15000 });
  for (const [name, v] of Object.entries(values)) {
    const el = f.locator(`[name="${name}"]`);
    if ((await el.count()) > 1 && (await el.first().getAttribute("type")) === "checkbox") {
      // A checkbox group (e.g. CRediT roles): tick each listed value.
      for (const one of String(v).split(",").map((x) => x.trim())) await f.locator(`[name="${name}"][value="${one}"]`).check();
      continue;
    }
    const tag = await el.evaluate((n) => n.tagName);
    // A kit Select keeps its value in a hidden input next to its combobox button.
    const combo = el.locator("xpath=ancestor::*[contains(concat(' ', @class, ' '), ' kit-select ')][1]").locator("[role=combobox]");
    if (tag === "INPUT" && (await el.getAttribute("type")) === "hidden" && (await combo.count())) {
      // Person pickers show names and keep the id as the option value, so match either.
      await chooseIn(page, combo, v);
    } else if (tag === "SELECT") {
      // Person pickers show names and keep the id as the option value, so match either.
      const opt = el.locator(`option[value="${String(v)}"]`).or(el.locator("option", { hasText: String(v) }));
      await opt.first().waitFor({ state: "attached", timeout: 15000 });
      await el.selectOption(String(v)).catch(() => el.selectOption({ label: String(v) }));
    } else await el.fill(String(v));
  }
  for (const [name, content] of Object.entries(files))
    await f.locator(`[name="${name}"]`).setInputFiles({ name: `${name}.bin`, mimeType: "application/octet-stream", buffer: Buffer.from(content) });
  for (const label of click) await f.getByRole("button", { name: label }).click();
  const resp = page.waitForResponse((r) => r.url().startsWith(API) && r.request().method() === method, { timeout: 30000 });
  await f.locator("button[type=submit]").click();
  const r = await resp;
  const body = await r.text().catch(() => "");
  check(r.status() >= 200 && r.status() < 300, `${method} ${r.url().slice(API.length)} -> ${r.status()} ${body.slice(0, 300)}`);
  return JSON.parse(body || "null");
}

/** Open a group-scoped screen and require every list it loads to answer 2xx. */
async function lists(m, slug, group) {
  const { page } = m;
  const seen = [];
  const on = (r) => { if (r.url().startsWith(API) && r.request().method() === "GET" && !/\/groups$|\/account\/|\/profile\//.test(r.url())) seen.push(r); };
  page.on("response", on);
  await page.goto(`${WEB}/${slug}`);
  await pickGroup(page, group);
  await page.waitForLoadState("networkidle");
  page.off("response", on);
  const withGroup = seen.filter((r) => r.url().includes("group_id=") || r.url().includes("target_id="));
  check(withGroup.length > 0, "no group-scoped list was requested");
  const bad = seen.filter((r) => r.status() >= 300);
  check(bad.length === 0, bad.map((r) => `${r.status()} ${r.url().slice(API.length)}`).join(", "));
}

const browser = await chromium.launch();
const ada = await member(browser, ADA_U);
const bea = await member(browser, BEA_U);
const cy = await member(browser, CY_U);
const G = { ada: `Ada lab ${RUN}`, solo: `Ada solo ${RUN}`, bea: `Bea lab ${RUN}` };
const st = {};

await step("age gate: a member who has not done the age check cannot create a group (403), then does it", () => signIn(ada, async () => {
  const r = await apiAs(ada.page, "POST", "/groups", { name: "too early" });
  check(r.status === 403 && /age check/.test(r.body?.detail ?? ""), `POST /groups before the age check -> ${r.status} ${JSON.stringify(r.body)}`);
  const t = await ada.page.evaluate(() => document.body.innerText);
  check(!/18|adult/i.test(t), "the sign-in page mentions an age");
}));
FEATURES = (await apiAs(ada.page, "GET", "/features").catch(() => ({ body: null }))).body;
console.log(`  features on for ada: ${Object.keys(FEATURES?.modules ?? {}).sort().join(", ") || "(could not read /v1/features)"}`);
await step("bea and cy sign in and do the age check", async () => { await signIn(bea); await signIn(cy); });
await step("setup: bea connects with ada; bea has a group ada is not in", async () => {
  const r = await apiAs(bea.page, "POST", "/requests", { to_user_id: ada.id, note: "Hello Ada, shall we work together on soils?" });
  check(r.status < 300, `request ${r.status} ${JSON.stringify(r.body)}`);
  const a = await apiAs(ada.page, "POST", `/requests/${r.body.id}/accept`, {});
  check(a.status < 300, `accept ${a.status} ${JSON.stringify(a.body)}`);
  const g = await apiAs(bea.page, "POST", "/groups", { name: G.bea });
  check(g.status < 300, `bea group ${g.status}`);
  st.beaGroup = g.body.id;
});
await step("groups: ada creates a group with bea from Chats", async () => {
  const { page } = ada;
  await page.goto(`${WEB}/chats`);
  // New group: a two-step sheet (About, then People)
  await page.getByRole("button", { name: "New group" }).first().click();
  const sheet = page.getByRole("dialog", { name: "New group" });
  await sheet.getByLabel("Group name", { exact: true }).fill(G.ada);
  await sheet.getByRole("button", { name: "Next" }).click();
  await sheet.getByLabel(new RegExp(`${BEA_U} ${RUN}`)).check();
  const resp = page.waitForResponse((r) => r.url() === `${API}/v1/groups` && r.request().method() === "POST");
  await sheet.getByRole("button", { name: "Create group" }).click();
  const r = await resp;
  check(r.status() === 201, `POST /groups -> ${r.status()}`);
  st.adaGroup = (await r.json()).id;
  const solo = await apiAs(page, "POST", "/groups", { name: G.solo });
  check(solo.status === 201, "solo group");
});
await step("groups: cy asks to join Ada lab, ada approves on the group page", async () => {
  const { page } = cy;
  await page.goto(`${WEB}/chats`);
  check(st.adaGroup, "no group from the step before");
  // Chats > More chat actions > Join with an invite link (a sheet)
  await page.getByRole("button", { name: "More chat actions" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Join with an invite link/ }).click();
  const sheet = page.getByRole("dialog", { name: "Join with an invite link" });
  await sheet.getByLabel("Invite link or group name").fill(st.adaGroup);  // the old id path still works
  const resp = page.waitForResponse((r) => r.url().endsWith("/join-requests") && r.request().method() === "POST");
  await sheet.getByRole("button", { name: "Ask to join" }).click();
  check((await resp).status() === 201, "join request not 201");
  // Ada: the group's Manage page > Join requests (a sheet)
  await ada.page.goto(`${WEB}/chats/${st.adaGroup}/manage`);
  await ada.page.getByRole("button", { name: /^.?Join requests/ }).click();
  const ok = ada.page.waitForResponse((r) => r.url().endsWith("/approve") && r.request().method() === "POST");
  await ada.page.getByRole("dialog").getByRole("button", { name: "Approve" }).click();
  check((await ok).status() < 300, "approve not 2xx");
});

const FILE = "agora live forms check " + RUN;
// Features with a screen of their own instead of the generic forms (their whole flows: web/e2e/hidden-features.live.mjs).
/** Press `go` on an own screen; the first answer to a POST must be 2xx. */
async function posts(m, go) {
  const resp = m.page.waitForResponse((r) => r.url().startsWith(API) && r.request().method() === "POST", { timeout: 30000 });
  await go();
  const r = await resp;
  check(r.status() >= 200 && r.status() < 300, `POST ${r.url().slice(API.length)} -> ${r.status()} ${(await r.text().catch(() => "")).slice(0, 300)}`);
}
/** A kit Select by its label, by the words of the option. */
const pickIn = async (m, scope, label, option) => {
  await scope.getByRole("combobox", { name: label }).click();
  await m.page.getByRole("option", { name: option }).first().click();
};
const own = [
  ["ip-registry: a record (file fingerprint made in the browser)", "ip-registry", async (m) => {
    await m.page.goto(`${WEB}/ip-registry`);
    await m.page.getByRole("tab", { name: "Register" }).click();
    const f = m.page.getByRole("form", { name: "Register something" });
    await f.getByLabel("Name", { exact: true }).fill(`Soil model ${RUN}`);
    await f.locator("input[type=file]").setInputFiles({ name: "model.bin", mimeType: "application/octet-stream", buffer: Buffer.from(FILE) });
    await f.getByText("fingerprint ready").waitFor();
    await posts(m, () => f.getByRole("button", { name: "Register", exact: true }).click());
    await m.page.waitForURL(/\/ip-registry\/records\//);
  }],
  ["ledger: add work with credit roles", "ledger", async (m) => {
    await m.page.goto(`${WEB}/ledger?group=${st.adaGroup}`);
    await m.page.getByRole("button", { name: "Add work" }).first().click();
    const f = m.page.getByRole("form", { name: "Add work" });
    await f.getByLabel("Its name").fill("paper-1");
    await f.getByLabel("What did you do?").fill("Wrote the analysis.");
    await f.getByText("Credit roles", { exact: true }).click();
    for (const role of ["Software", "Formal analysis"]) await f.getByRole("checkbox", { name: role }).check();
    await posts(m, () => f.getByRole("button", { name: "Add to the ledger" }).click());
    await m.page.getByText("Nobody has confirmed it yet").waitFor();
  }],
  ["settle-it: invite somebody", "settle-it", async (m) => {
    await m.page.goto(`${WEB}/settle-it`);
    const f = m.page.getByRole("form", { name: "Start a disagreement" });
    await pickIn(m, f, "With", new RegExp(`${BEA_U} ${RUN}`));
    await f.getByLabel("What do you disagree about?").fill("Whether fungal networks buffer drought");
    await posts(m, () => f.getByRole("button", { name: "Send invitation" }).click());
    await m.page.waitForURL(/\/settle-it\/[^/]+$/);
  }],
  ["governance: adopt a charter", "governance", async (m) => {
    await m.page.goto(`${WEB}/governance?group=${G.ada}`);
    await m.page.getByRole("tab", { name: "Rules" }).click();
    await posts(m, () => m.page.getByRole("button", { name: "Use these rules" }).click());
  }],
  ["governance: new proposal", "governance", async (m) => {
    await m.page.goto(`${WEB}/governance?group=${G.ada}`);
    await m.page.getByRole("button", { name: "New proposal" }).click();
    const f = m.page.getByRole("form", { name: "New proposal" });
    await f.getByLabel("Your question, answered with yes or no").fill(`Buy a microscope ${RUN}`);
    await posts(m, () => f.getByRole("button", { name: "Start the vote" }).click());
  }],
];
const cases = [
  ["opportunities: share an opportunity", ada, { slug: "opportunities", path: "opportunities?tab=share", form: "Share an opportunity", values: { title: `Drought grant ${RUN}`, url: "https://example.org/call" } }],
  ["replicate: new challenge", ada, { slug: "replicate", path: "replicate?tab=new", form: "Ask for a replication", values: { subject_id: "10.1234/soil.2026", title: `Replicate soil result ${RUN}` } }],
  ["over-my-shoulder: request help (urgency)", ada, { slug: "over-my-shoulder", form: "Request help", values: { instrument: "Confocal microscope", problem: "Laser will not align" } }],
  ["over-my-shoulder: be a helper (PUT)", bea, { slug: "over-my-shoulder", form: "Become a helper", method: "PUT", values: { skills_text: "Microscopes, confocal" } }],
  ["cold-read: submit an abstract", ada, { slug: "cold-read", form: "Submit for a cold read", values: { title: `Soil ${RUN}`, abstract: "We measured how quickly soil microbes recover after a drought in three grassland sites. Recovery took weeks rather than days, and the slowest communities were the ones that had been most diverse before. This suggests diversity alone does not guarantee resilience." } }],
  ["missing-piece: post a missing piece", ada, { slug: "missing-piece", path: "missing-piece/new", form: "Post a missing piece", values: { title: `Need a crystallographer ${RUN}`, description: "To solve one structure." } }],
];
const MODULE = {
  "ip-registry": "ipregistry", opportunities: "missingpiece", replicate: "missingpiece", ledger: "ledger",
  governance: "governance", "paper-rooms": "paperrooms", "settle-it": "settleit", "over-my-shoulder":
  "overmyshoulder", "outside-ear": "outsideear", "cold-read": "coldread", "missing-piece": "missingpiece", payments:
  "payments", "near-miss": "nearmiss", "signed-skills": "signedskills", "look-then-pay": "lookthenpay",
  "anomaly-drawer": "anomaly", "making-of": "makingof", "if-we-vanish": "ifwevanish", "favor-loops": "favorloops",
  publishing: "publishing" };
const isOn = (slug) => !!FEATURES?.modules?.[MODULE[slug]];
const skipped = [];
async function offOrRun(name, slug, run) {
  if (isOn(slug)) return step(name, run);
  skipped.push(name);
  console.log(`OFF  ${name} (module ${MODULE[slug]} is switched off on this server)`);
  if (offChecked.has(slug)) return;
  offChecked.add(slug);
  await step(`${slug}: hidden while ${MODULE[slug]} is off ("Not available yet", not linked)`, () => offScreen(ada, slug));
}
for (const [name, who, spec] of cases) {
  const values = Object.fromEntries(Object.entries(spec.values ?? {}).map(([k, v]) => [k, typeof v === "function" ? v() : v]));
  await offOrRun(name, spec.slug, () => submit(who, { ...spec, values }));
}
for (const [name, slug, run] of own) await offOrRun(name, slug, () => run(ada));
await offOrRun("over-my-shoulder: go on call", "over-my-shoulder", async () => {
  const { page } = bea;
  await page.goto(`${WEB}/over-my-shoulder`);
  const resp = page.waitForResponse((r) => r.url().startsWith(API) && r.url().endsWith("/helper/on-call"), { timeout: 30000 });
  await page.getByRole("button", { name: "On call for 1 hour" }).click();
  check((await resp).status() < 300, "on call not 2xx");
});
await offOrRun("anomaly-drawer: log a result", "anomaly-drawer", async () => {
  const { page } = ada;
  await page.goto(`${WEB}/anomaly-drawer/new`);
  const fill = (label, v) => page.getByLabel(label, { exact: true }).fill(v);
  await fill("What you studied", "Arabidopsis roots");
  await fill("What you measured", "Root hair length");
  await fill("How you measured it", "Confocal imaging");
  await page.getByLabel("Higher, or more than expected").check();
  await fill("What you expected", "Shorter root hairs under drought");
  await fill("What you saw", "Root hairs grew twice as long under drought");
  const resp = page.waitForResponse((r) => r.url().startsWith(API) && r.request().method() === "POST", { timeout: 30000 });
  await page.getByRole("button", { name: "Put it in the drawer" }).click();
  const r = await resp;
  check(r.status() === 201, `POST ${r.url().slice(API.length)} -> ${r.status()}`);
});
// Features with their own screens (no generic form): hidden while off, and the page opens without an error while on.
const OWN_SCREEN = { publishing: "publishing", "making-of": "makingof", rosetta: "rosetta", folklore: "folklore", "forgetful-referee": "referee",
  score: "score", "traveling-analysis": "travelinganalysis", "house-exam": "houseexam", "field-verdict": "fieldverdict",
  "blind-validation": "blindvalidation", "outside-testers": "outsidetesters" };
Object.assign(MODULE, OWN_SCREEN);
for (const slug of Object.keys(OWN_SCREEN))
  await offOrRun(`${slug}: its screen opens`, slug, async () => {
    const bad = [];
    const on = (r) => { if (r.url().startsWith(API) && r.status() >= 500) bad.push(`${r.status()} ${r.url().slice(API.length)}`); };
    ada.page.on("response", on);
    await ada.page.goto(`${WEB}/${slug}`);
    await ada.page.getByRole("heading", { level: 1 }).first().waitFor({ timeout: 20000 });
    await ada.page.waitForLoadState("networkidle");
    ada.page.off("response", on);
    check(bad.length === 0, bad.join(", "));
  });

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed; ${skipped.length} form checks not run because their module is off`);
for (const f of failed) console.log(`  FAIL ${f.name}: ${f.why}`);
process.exit(failed.length);
