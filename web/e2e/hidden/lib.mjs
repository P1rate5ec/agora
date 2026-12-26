// Shared parts of web/e2e/hidden-features.live.mjs: members (one browser context each), developer sign-in on the real
// sign-in page, steps, and the checks every step gets for free: no page error, no console error, no unexpected 4xx/5xx
// answer, no failed request on any member's screen since the last step.
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";

const env = process.env;
export const WEB = env.AGORA_LIVE_WEB_URL;
export const API = env.AGORA_LIVE_API_URL;
const SHOTS = env.AGORA_LIVE_WEB_SHOTS;
export const RUN = Date.now().toString(36).slice(-4);
export const results = [];
export const members = [];

/** False only in scripts/feature_alone.sh, for a module that is not open there: its steps are not part of the walk. */
export const isOn = (module) => env.AGORA_ALONE !== "1" || (env.AGORA_FEATURES_ENABLED ?? "").split(",").includes(module);

export function check(ok, message) {
  if (!ok) throw new Error(message);
}

/** scripts/live_hidden_helper.py: one worker job now, or one SQL statement (to move a date into the past). */
export function helper(...args) {
  return execFileSync(env.LIVE_HIDDEN_PY, [env.LIVE_HIDDEN_HELPER, ...args], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
}
export function job(name) {
  const said = helper("job", name);
  check(said === "ok", `job ${name}: ${said}`);
}

/** One step. It fails when `fn` throws, or when any member's screen logged a problem while it ran. */
export async function step(name, fn) {
  for (const m of members) m.issues.length = 0;
  const problems = [];
  try {
    await fn();
  } catch (e) {
    problems.push(String(e?.message ?? e).replace(/\u001b\[\d+m/g, "").split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 5).join(" | "));
    for (const m of members.filter((x) => x.used)) await shot(m, `FAIL-${name}-${m.key}`);
  }
  for (const m of members) for (const i of m.issues) problems.push(`[${m.key}] ${i}`);
  for (const m of members) { m.issues.length = 0; m.used = false; m.expected.length = 0; }
  results.push({ name, ok: !problems.length, why: [...new Set(problems)].slice(0, 4) });
  console.log(`${problems.length ? "FAIL" : "PASS"} ${name}${problems.length ? `: ${[...new Set(problems)].slice(0, 4).join("\n       ")}` : ""}`);
  return !problems.length;
}
export function skip(name, why) {
  results.push({ name, skipped: true, why: [why] });
  console.log(`SKIP ${name}: ${why}`);
}

export async function shot(m, name) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await m.page.screenshot({ path: join(SHOTS, `${name.replace(/[^a-z0-9-]+/gi, "_").slice(0, 90)}.png`), fullPage: true }).catch(() => {});
}

export async function launch() {
  const { chromium } = createRequire(import.meta.url)("playwright");
  return chromium.launch(env.AGORA_SMOKE_CHROMIUM ? { executablePath: env.AGORA_SMOKE_CHROMIUM } : {});
}

export async function member(browser, key, name, roles = "") {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true, locale: "en-CA", timezoneId: "America/Toronto" });
  await context.grantPermissions(["clipboard-read", "clipboard-write"]).catch(() => {});
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const m = { key, id: `u_${key}`, name, roles, context, page, issues: [], open: new Set(), expected: [], used: false, seen: null };
  watch(m, page);
  context.on("page", (p) => { if (p !== page) watch(m, p); });
  members.push(m);
  return m;
}

function watch(m, page) {
  page.on("request", (r) => { if (["xhr", "fetch", "document"].includes(r.resourceType()) && !/event-stream/.test(r.headers().accept ?? "")) m.open.add(r); });
  // A page change can cut a request off without a word: done is when its answer came, and a new page starts from nothing.
  for (const end of ["requestfinished", "requestfailed"]) page.on(end, (r) => m.open.delete(r));
  page.on("response", (r) => m.open.delete(r.request()));
  page.on("framenavigated", (f) => { if (f === page.mainFrame()) m.open.clear(); });
  page.on("pageerror", (e) => m.issues.push(`page error on ${at(page)}: ${e.message}`));
  page.on("console", (c) => {
    // The browser logs a line for every 4xx/5xx; the answer itself is judged below, with its method and body.
    if (c.type() === "error" && !/Failed to load resource/.test(c.text())) m.issues.push(`console error on ${at(page)}: ${c.text().slice(0, 300)}`);
  });
  page.on("requestfailed", (r) => {
    if (!/ERR_ABORTED/.test(r.failure()?.errorText ?? "")) m.issues.push(`request failed: ${r.method()} ${r.url()} ${r.failure()?.errorText}`);
  });
  page.on("response", async (r) => {
    if (r.url().startsWith(API)) m.seen?.push(r);
    if (r.status() < 400) return;
    const path = r.url().replace(API, "").replace(WEB, "web:");
    const hit = m.expected.find((e) => e.status === r.status() && path.includes(e.path));
    if (hit) return;
    const line = `${r.status()} ${r.request().method()} ${path}`;
    m.issues.push(line);
    const body = await r.text().catch(() => "");
    const i = m.issues.indexOf(line);
    if (i >= 0) m.issues[i] = `${line} ${body.slice(0, 200)}`;
  });
}
const at = (page) => { try { return new URL(page.url()).pathname; } catch { return page.url(); } };

/** In the running step, an answer with this status on this path is what should happen. */
export const expectStatus = (m, status, path) => m.expected.push({ status, path });

export async function apiAs(m, method, path, body) {
  const r = await fetch(`${API}/v1${path}`, { method, headers: { Authorization: `Bearer dev:${m.id}${m.roles ? `:${m.roles}` : ""}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await r.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* not JSON */ }
  return { status: r.status, body: json, text };
}
/** Setup outside the feature under test: must succeed. */
export async function must(m, method, path, body) {
  const r = await apiAs(m, method, path, body);
  check(r.status < 300, `setup ${method} ${path}: ${r.status} ${r.text.slice(0, 300)}`);
  return r.body;
}

export async function signIn(m) {
  const { page } = m;
  helper("person", m.id);
  m.used = true;
  await page.goto(`${WEB}/signin`);
  await page.locator("#dev-user").fill(`${m.id}${m.roles ? `:${m.roles}` : ""}`);
  await page.locator("form.card button[type=submit]").click();
  await page.locator("#birth-date").fill("1990-04-12");
  const terms = page.locator(".door-terms input");
  if (await terms.count()) await terms.check();
  await page.locator("form.entry-age button[type=submit]").click();
  await page.waitForURL(/\/(onboarding|home)/);
  for (const [s, data] of [["basics", { display_name: m.name, bio: "Soil scientist." }],
    ["research", { fields: ["Ecology"], methods: ["Bayesian inference"], topics: ["soil fungi"] }],
    ["goals", { career_stage: "postdoc", goals: ["collaborator"] }],
    ["open", { open_questions: ["How do fungal networks respond to drought?"] }]]) await must(m, "PUT", "/profile/onboarding", { step: s, data });
}

/** Every request of the page is answered and nothing moves any more. */
export async function settle(m) {
  // Not waitForLoadState("networkidle"): once a page was idle, that answers at once for anything a press starts.
  const until = Date.now() + 10000;
  for (let quiet = Date.now(); Date.now() - quiet < 300 && Date.now() < until; await m.page.waitForTimeout(50)) if (m.open.size) quiet = Date.now();
}
export async function open(m, path) {
  m.used = true;
  await m.page.goto(`${WEB}${path}`);
  await m.page.locator("h1").first().waitFor();
  await settle(m);
}
export async function text(m) {
  return (await m.page.locator("body").innerText()).replace(/\s+/g, " ");
}
/** The words are on the screen (waits for them). */
export async function sees(m, what, scope = m.page) {
  m.used = true;
  await scope.getByText(what).filter({ visible: true }).first().waitFor({ timeout: 15000 })
    .catch(() => { throw new Error(`${m.key} does not see ${what} on ${at(m.page)}`); });
}
export async function gone(m, what) {
  await m.page.getByText(what).filter({ visible: true }).first().waitFor({ state: "hidden", timeout: 15000 })
    .catch(() => { throw new Error(`${m.key} still sees ${what} on ${at(m.page)}`); });
}
/** Press a button or link by its accessible name, inside `scope`. */
export async function press(m, name, scope = m.page, role = "button") {
  m.used = true;
  await scope.getByRole(role, typeof name === "string" ? { name, exact: true } : { name }).filter({ visible: true }).first().click();
}
export const sheet = (m, name) => (name ? m.page.getByRole("dialog", { name }) : m.page.getByRole("dialog").last());
/** The kit's Select (a combobox button with a listbox): by visible words. */
export async function choose(m, combo, option) {
  await combo.click();
  const list = m.page.locator(`[id="${await combo.getAttribute("aria-controls")}"]`);
  await list.getByRole("option", typeof option === "string" ? { name: option, exact: true } : { name: option }).first().click();
}
/** A person picker with a type-ahead list. */
export async function pickPerson(m, label, name, scope = m.page) {
  await scope.getByRole("combobox", { name: label }).fill(name.slice(0, 6));
  await scope.getByRole("option", { name }).first().click();
}
/** Everyone named votes yes on the group's open proposal, on the governance screen. */
export async function voteYes(voters, groupName, proposal) {
  for (const m of voters) {
    await open(m, "/governance");
    await choose(m, m.page.locator("#group-picker"), groupName);
    await m.page.getByRole("listitem").filter({ hasText: proposal }).filter({ has: m.page.getByRole("button", { name: "Vote yes" }) })
      .first().getByRole("button", { name: "Vote yes" }).click();
    await settle(m);
  }
}
export async function download(m, act) {
  const [d] = await Promise.all([m.page.waitForEvent("download"), act()]);
  const { readFileSync } = await import("node:fs");
  return { name: d.suggestedFilename(), bytes: readFileSync(await d.path()) };
}

/** The given screens at 390 wide: nothing sticks out sideways. */
export async function fits(m, paths) {
  await m.page.setViewportSize({ width: 390, height: 844 });
  try {
    for (const p of paths) {
      await open(m, p);
      await noOverflow(m, p);
      await shot(m, `390-${p}`);
    }
  } finally {
    await m.page.setViewportSize({ width: 1280, height: 900 });
  }
}
export async function noOverflow(m, where = at(m.page)) {
  const wide = await m.page.evaluate(() => {
    const w = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth <= w + 1) return null;
    const worst = [...document.querySelectorAll("body *")].map((e) => [e.getBoundingClientRect().right, e])
      .filter(([r]) => r > w + 1).sort((a, b) => b[0] - a[0])[0];
    return `${document.documentElement.scrollWidth} > ${w}${worst ? `, ${worst[1].tagName}.${String(worst[1].className).slice(0, 60)}` : ""}`;
  });
  check(!wide, `sideways scrolling at 390 on ${where}: ${wide}`);
}

/** Someone with no part in it: neither the screens nor any answer behind them hold one of the private texts. */
export async function outsiderSees(m, paths, secrets, notFoundOn = []) {
  for (const p of paths) {
    for (const x of notFoundOn) m.expected.push({ status: 404, path: x }, { status: 403, path: x });
    m.seen = [];
    await open(m, p);
    const seen = m.seen;
    m.seen = null;
    const shown = await text(m);
    for (const s of secrets) check(!shown.includes(s), `outsider's screen ${p} shows "${s}"`);
    for (const r of seen) {
      const body = await r.text().catch(() => "");
      for (const s of secrets) check(!body.includes(s), `an answer behind outsider's screen ${p} holds "${s}": ${r.url().replace(API, "")}`);
    }
  }
}
export async function tab(m, name) {
  m.used = true;
  await m.page.getByRole("tab", { name }).first().click();
  await settle(m);
}
/** A button that asks before it acts (ConfirmButton: press again) or for a line of text (AskButton: `fill`). */
export async function confirm(m, label, yes, fill, scope = m.page) {
  await press(m, label, scope);
  const box = scope.locator(".inline-ask").last();
  if (fill !== undefined) await box.getByRole("textbox").fill(fill);
  await press(m, yes, box);
  await settle(m);
}
/** A plain file input by its label. */
export async function giveFile(m, label, name, body, scope = m.page) {
  await scope.locator("input[type=file]").and(scope.getByLabel(label)).first().setInputFiles({ name, mimeType: "application/octet-stream", buffer: Buffer.from(body) });
}
