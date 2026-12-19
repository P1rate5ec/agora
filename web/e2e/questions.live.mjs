// Questions + communities live walk (the founder 2026-12-10: a Reddit-style forum with communities in the launch core).
// Three FRESH members (infra/deploy/test-server/e2e.sh questions) walk it in Chromium against the real API and
// Keycloak at phone 390x844 and desktop 1280x860: request a community, staff approval (done by e2e.sh on the server,
// as a stand-in for the staff review page, which needs a staff account with two-step sign-in), join, ask in it,
// answer anonymously, vote, notifications, admin remove/restore and ban (the admin never learns the anonymous
// writer), and the banned member refused. Every screen is checked against the launch-core UI gates (core.live.mjs).
// The exit code is the number of failed steps. Env: as core.live.mjs.
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const env = process.env;
const [WEB, API, KC, PASSWORD] = [env.AGORA_LIVE_WEB_URL, env.AGORA_LIVE_API_URL, env.AGORA_LIVE_KEYCLOAK_URL, env.AGORA_LIVE_WEB_PASSWORD];
const USERS = [env.AGORA_LIVE_ADA, env.AGORA_LIVE_BEA, env.AGORA_LIVE_CY];
const SHOTS = env.AGORA_LIVE_WEB_SHOTS || "/tmp/agora-questions";
if (!(WEB && API && KC && PASSWORD && USERS.every(Boolean))) {
  console.log("SKIP: needs a deployment and three fresh members (infra/deploy/test-server/e2e.sh questions)");
  process.exit(0);
}
const { chromium } = require("playwright");
mkdirSync(SHOTS, { recursive: true });
const RUN = Date.now().toString(36).slice(-5);
const PHONE = { width: 390, height: 844 };
const DESK = { width: 1280, height: 860 };
const ENGINE = /zulip|mastodon/i;
const AGE = /\b(13|16|18|21)\s*\+|\b(13|16|18|21) (years|or older)|adults? only|over (13|18)\b/i;
const results = [];
const table = {};  // flow -> { phone, desktop }
const errorsByScreen = {};
let current = "start";

const check = (c, m) => { if (!c) throw new Error(m); };
async function step(name, fn) {
  const t0 = Date.now();
  try {
    await fn();
    results.push({ name, ok: true });
    console.log(`PASS ${name} (${Date.now() - t0} ms)`);
    return true;
  } catch (e) {
    results.push({ name, ok: false, why: String(e?.message ?? e).split("\n")[0] });
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 3).join(" | ")}`);
    for (const m of members) await m.page.screenshot({ path: `${SHOTS}/questions-FAIL-${results.length}-${m.key}.png` }).catch(() => undefined);
    return false;
  }
}
/** A flow at one viewport: recorded in the PASS/FAIL table. */
async function flow(name, vw, fn) {
  const ok = await step(`${name} [${vw}]`, fn);
  (table[name] ??= {})[vw] = ok ? "PASS" : "FAIL";
}

const members = [];
async function member(browser, key, username) {
  const context = await browser.newContext({ viewport: DESK, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const note = (kind, text) => ((errorsByScreen[current] ??= []).push(`[${key}] ${kind} ${text}`.slice(0, 300)));
  page.on("pageerror", (e) => note("pageerror", e.message));
  page.on("console", (msg) => { if (msg.type() === "error") note("console", msg.text()); });
  page.on("requestfailed", (r) => { if (!/aborted/i.test(r.failure()?.errorText ?? "")) note("requestfailed", `${r.method()} ${r.url()} ${r.failure()?.errorText}`); });
  page.on("response", (r) => {
    if (r.url().startsWith(API) && r.status() >= 400 && r.request().method() !== "OPTIONS") note("api", `${r.status()} ${r.request().method()} ${r.url().slice(API.length)}`);
  });
  const m = { key, username, context, page };
  members.push(m);
  return m;
}

async function apiAs(page, method, path, body) {
  return page.evaluate(async ({ api, method, path, body }) => {
    const s = JSON.parse(sessionStorage.getItem("agora.session") || "null");
    const r = await fetch(`${api}/v1${path}`, { method, headers: { Authorization: `Bearer ${s?.accessToken}`, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, body: await r.json().catch(() => null) };
  }, { api: API, method, path, body });
}

async function setSize(m, vw) {
  await m.page.setViewportSize(vw === "phone" ? PHONE : DESK);
}

const gateTable = {};  // screen -> { phone, desktop }: "ok" or the problems found
/** Checks a screen against the UI gates at the page's current size and screenshots it. A gate problem is recorded as
 * its own failed step ("UI gates: <screen> [<size>]") and does not stop the flow that is being walked. */
async function gates(m, screenName, vw) {
  const { page } = m;
  current = screenName;
  const bad = [];
  const want = (c, msg) => { if (!c) bad.push(msg); };
  await page.waitForLoadState("networkidle", { timeout: 10000 }).catch(() => undefined);
  // no indefinite spinner: whatever says "Loading" must be gone within 10 s
  const spin = page.locator("[aria-busy=true], :text-matches('^(Loading|Searching)…$')");
  await spin.first().waitFor({ state: "hidden", timeout: 10000 }).catch(() => undefined);
  want((await spin.filter({ visible: true }).count()) === 0, "still loading after 10 s");
  const text = await page.evaluate(() => document.body.innerText);
  want(!ENGINE.test(text) && !ENGINE.test(await page.title()), `names an engine (${text.match(ENGINE)?.[0]})`);
  want(!AGE.test(text), `states an age ("${text.match(AGE)?.[0]}")`);
  if (vw === "phone") {
    const g = await page.evaluate(() => {
      if (!location.hash) window.scrollTo(0, 0);  // a #section link is measured where it lands
      const W = window.innerWidth;
      const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
        return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && !e.closest(".sr-only,[hidden],[aria-hidden=true]"); };
      const clipped = [...document.querySelectorAll("main *, header *, nav.bottom-nav *")].filter((e) => {
        if (!vis(e) || e.closest("[data-scroll-x], .kit-hscroll, .tabs, pre, code, table")) return false;
        const r = e.getBoundingClientRect();
        return r.right > W + 1 && r.left < W;
      }).slice(0, 4).map((e) => `${e.tagName.toLowerCase()}.${String(e.className).split(" ")[0]} "${(e.textContent || "").trim().slice(0, 30)}" right=${Math.round(e.getBoundingClientRect().right)}`);
      // the first visible element with text of its own (the skip link and screen-reader text excluded): a blank band
      // above the content fails, a top bar or page header counts as content
      const ownText = (e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 1);
      const first = [...document.body.querySelectorAll("*")].find((e) => vis(e) && ownText(e) && !e.closest(".skip-link, [class*=skip]")
        && e.getBoundingClientRect().bottom > 0);
      const small = [...document.querySelectorAll("main .btn-primary, nav.bottom-nav a, .mobile-bar .icon-btn")].filter(vis)
        .map((e) => ({ t: (e.getAttribute("aria-label") || e.textContent || "").trim().slice(0, 30), r: e.getBoundingClientRect() }))
        .filter((x) => x.r.width < 44 || x.r.height < 44).slice(0, 4).map((x) => `"${x.t}" ${Math.round(x.r.width)}x${Math.round(x.r.height)}`);
      return { scrollW: document.documentElement.scrollWidth, clipped, top: first ? Math.round(first.getBoundingClientRect().top) : null,
        firstText: first ? (first.textContent || "").trim().slice(0, 30) : null, small };
    });
    want(g.scrollW <= 391, `page is ${g.scrollW}px wide on a 390px phone`);
    want(g.clipped.length === 0, `cut off at the right edge: ${g.clipped.join("; ")}`);
    want(g.top !== null && g.top <= 80, `first content "${g.firstText}" starts at ${g.top}px`);
    want(g.small.length === 0, `primary targets under 44x44: ${g.small.join("; ")}`);
  }
  await page.screenshot({ path: `${SHOTS}/questions-${screenName}-${vw}.png`, fullPage: true });
  (gateTable[screenName] ??= {})[vw] = bad.length ? bad.join("; ") : "ok";
  if (bad.length) {
    results.push({ name: `UI gates: ${screenName} [${vw}]`, ok: false, why: bad.join("; ") });
    console.log(`FAIL UI gates: ${screenName} [${vw}]: ${bad.join("; ")}`);
  }
}

/** Open a screen and check it at both sizes (phone first, then desktop; the page is left at desktop size). */
async function both(m, flowName, path, screenName, ready) {
  for (const vw of ["phone", "desktop"]) {
    await flow(flowName, vw, async () => {
      await setSize(m, vw);
      if (path) await m.page.goto(`${WEB}${path}`);
      if (ready) await ready(m.page, vw);
      await gates(m, screenName, vw);
    });
  }
  await setSize(m, "desktop");
}

async function signIn(m) {
  const { page } = m;
  current = "signin";
  await page.goto(`${WEB}/signin`);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL((u) => u.href.startsWith(KC), { timeout: 20000 });
  await page.fill("#username", m.username);
  await page.fill("#password", PASSWORD);
  await page.click("#kc-login");
  await page.getByText("One quick check").waitFor({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  const t = await page.evaluate(() => document.body.innerText);
  check(!AGE.test(t), `the age check states an age: ${t.match(AGE)?.[0]}`);
  await page.getByLabel("Date of birth").fill("1990-04-12");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding/, { timeout: 20000 });
  m.id = (await apiAs(page, "GET", "/account/me")).body?.user_id;
}

/** Picks an option of a kit Select (a role=combobox button that opens a listbox; no native <select> in the app). */
async function choose(page, selector, value) {
  const c = page.locator(selector);
  await c.click();
  await page.locator(`[id="${await c.getAttribute("aria-controls")}"] [role=option][data-value="${value}"]`).click();
}
async function addList(page, label, values) {
  for (const v of values) { await page.getByLabel(label, { exact: true }).fill(v); await page.getByLabel(label, { exact: true }).press("Enter"); }
}
/** The three onboarding chapters through the UI; screenshots of each at the member's current size. */
async function onboard(m, p, vw) {
  const { page } = m;
  const next = () => page.getByRole("button", { name: /^(Save and continue|Finish)$/ }).click();
  const title = (t) => page.getByRole("heading", { level: 1, name: t }).waitFor({ timeout: 15000 });
  await title("About you");
  await page.getByLabel("Display name").waitFor({ timeout: 15000 });  // the form, not the "…" while it loads
  await gates(m, "onboarding-1", vw);
  await page.getByLabel("Display name").fill(p.name);
  await page.getByLabel("Short bio").fill(p.bio);
  await addList(page, "Fields", p.fields);
  await addList(page, "Methods", p.methods);
  await addList(page, "Topics", p.topics);
  await choose(page, "#career", p.career);
  await next(); await title("What you are looking for");
  await gates(m, "onboarding-2", vw);
  await page.getByLabel("collaborator").check();
  await addList(page, "Questions you are stuck on", p.questions);
  await next(); await title("Privacy and papers");
  if (p.methodsPublic) await choose(page, "#vis-methods", "public");  // so "why you match" may name them
  await gates(m, "onboarding-3", vw);
  await next();
  await page.waitForURL(/\/discover/, { timeout: 20000 });
}


const P = {
  ada: { name: `Ada Lovelace ${RUN}`, bio: `Computational ecologist ${RUN}.`, fields: ["Ecology"], methods: ["Network analysis"],
    topics: ["soil fungi"], career: "postdoc", questions: ["How do fungal networks respond to drought?"] },
  bea: { name: `Bea Okafor ${RUN}`, bio: "Applied mathematician.", fields: ["Applied mathematics"], methods: ["Network analysis"],
    topics: ["graph theory"], career: "faculty", questions: ["Which network measures predict resilience?"] },
  cy: { name: `Cy Tanaka ${RUN}`, bio: "Soil microbiologist.", fields: ["Ecology"], methods: ["Bayesian inference"],
    topics: ["drought"], career: "phd", questions: ["How fast do soil microbes recover?"] },
};
const SLUG = `walk-${RUN}`;
const TITLE = `Which stains show mycorrhizal hyphae best in field samples ${RUN}?`;
const ANSWER = `Trypan blue after KOH clearing works for us; ink-vinegar is a safer stand-in ${RUN}.`;

const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });
const ada = await member(browser, "ada", USERS[0]);
const bea = await member(browser, "bea", USERS[1]);
const cy = await member(browser, "cy", USERS[2]);
const st = {};

await flow("sign-in and onboarding", "phone", async () => { await setSize(ada, "phone"); await signIn(ada); await onboard(ada, P.ada, "phone"); });
await flow("sign-in and onboarding", "desktop", async () => { await signIn(bea); await onboard(bea, P.bea, "desktop"); });
await step("cy signs in and onboards (phone)", async () => { await setSize(cy, "phone"); await signIn(cy); await onboard(cy, P.cy, "phone"); });

await both(ada, "Questions list", "/questions", "list", async (page) => {
  await page.getByRole("heading", { level: 1, name: "Q&A" }).waitFor({ timeout: 15000 });
});

await flow("request a community", "phone", async () => {
  const { page } = ada;
  await setSize(ada, "phone");
  await page.goto(`${WEB}/questions/communities/new`);
  await page.getByLabel("Name").fill(`Mycorrhiza walk ${RUN}`);
  await page.getByLabel("Address").fill(SLUG);
  await page.getByLabel("What it is for").fill("Fungal networks in soil: methods, field work and data.");
  await page.getByLabel("Rules (optional)").fill("1. Stay on topic.\n2. Say how you know.");
  await gates(ada, "community-request", "phone");
  await page.getByRole("button", { name: "Send for review" }).click();
  await page.getByRole("status").filter({ hasText: "waiting for review" }).waitFor({ timeout: 15000 });
  await gates(ada, "community-request-sent", "phone");
});
await step("a community waiting for review is hidden from other members", async () => {
  const r = await apiAs(bea.page, "GET", `/questions/communities/${SLUG}`);
  check(r.status === 404, `bea got ${r.status} for a pending community`);
  const bad = await apiAs(bea.page, "POST", `/questions/staff/communities/${SLUG}/review`, { approve: true, note: "" });
  check(bad.status === 403, `a member could review a community (${bad.status})`);
});
await step("Agora staff approve it (server-side stand-in for the review page)", async () => {
  console.log(`  WAITING_FOR_APPROVAL ${SLUG}`);
  for (let i = 0; i < 60; i += 1) {
    const r = await apiAs(ada.page, "GET", `/questions/communities/${SLUG}`);
    if (r.body?.status === "approved") { check(r.body.role === "owner" && r.body.members === 1, `owner/members wrong: ${JSON.stringify(r.body)}`); return; }
    await new Promise((res) => setTimeout(res, 2000));
  }
  throw new Error("not approved within 120 s");
});
await step("ada is notified of the approval", async () => {
  const r = await apiAs(ada.page, "GET", "/notifications");
  const items = Array.isArray(r.body) ? r.body : r.body?.items ?? [];
  check(items.some((n) => n.kind === "questions.community"), `no questions.community notification (${items.map((n) => n.kind).join(",")})`);
});

await flow("community page and join", "desktop", async () => {
  const { page } = bea;
  await setSize(bea, "desktop");
  await page.goto(`${WEB}/questions?c=${SLUG}`);
  const head = page.getByRole("region", { name: `Mycorrhiza walk ${RUN}` });
  await head.waitFor({ timeout: 15000 });
  await head.getByRole("button", { name: "Community rules" }).click();  // the rules open in a sheet
  await page.getByRole("dialog").getByText("Say how you know").waitFor();
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await head.getByRole("button", { name: "Join" }).click();
  await head.getByRole("button", { name: "Joined" }).waitFor({ timeout: 15000 });
  await head.getByText("2 members").waitFor({ timeout: 15000 });
  await gates(bea, "community", "desktop");
});
await flow("community page and join", "phone", async () => {
  const { page } = cy;
  await page.goto(`${WEB}/questions?c=${SLUG}`);
  const head = page.getByRole("region", { name: `Mycorrhiza walk ${RUN}` });
  await head.getByRole("button", { name: "Join" }).click();
  await head.getByRole("button", { name: "Joined" }).waitFor({ timeout: 15000 });
  await gates(cy, "community", "phone");
});

await flow("ask in a community", "desktop", async () => {
  const { page } = bea;
  await page.goto(`${WEB}/questions/ask?c=${SLUG}`);
  await page.getByLabel("Question", { exact: true }).fill(TITLE);
  await page.getByLabel("Details (optional)").fill("Roots from three plots, fixed in ethanol. Which stain and clearing time?");
  // the community picker is a button naming the chosen community ("a/<slug> · <name>")
  check((await page.getByRole("button", { name: /^Community/ }).innerText()).includes(`a/${SLUG}`), "community not preselected");
  await page.getByText(`Rules of a/${SLUG}`).waitFor({ timeout: 10000 });
  await gates(bea, "ask", "desktop");
  await page.getByRole("button", { name: "Post question" }).click();
  await page.waitForURL((u) => /^\/questions\/[^/]+$/.test(u.pathname) && !u.pathname.endsWith("/ask"), { timeout: 20000 });
  st.qid = page.url().split("/").pop();
  await page.getByRole("heading", { level: 1, name: TITLE }).waitFor({ timeout: 15000 });
  await page.getByRole("link", { name: `a/${SLUG}` }).first().waitFor();
  await gates(bea, "question", "desktop");
});
await both(ada, "ask form", `/questions/ask?c=${SLUG}`, "ask", async (page) => { await page.getByLabel("Question", { exact: true }).waitFor({ timeout: 15000 }); });

await flow("answer anonymously and vote", "phone", async () => {
  const { page } = cy;
  await page.goto(`${WEB}/questions/${st.qid}`);
  await page.getByRole("heading", { level: 1, name: TITLE }).waitFor({ timeout: 15000 });
  await page.getByRole("group", { name: "Vote on this question" }).getByRole("button", { name: "Upvote" }).click();
  await page.getByLabel("Score 1").first().waitFor({ timeout: 10000 });
  await page.getByRole("button", { name: /^Write an answer/ }).first().click();  // the answer composer is a sheet
  const sheet = page.getByRole("dialog", { name: "Your answer" });
  await sheet.getByLabel("Write an answer").fill(ANSWER);
  await sheet.getByLabel("Post anonymously").check();
  await sheet.getByRole("button", { name: "Post answer" }).click();
  // Only the Answers region: while the sheet slides away its (inert) text box still holds the same words.
  await page.getByRole("region", { name: "Answers" }).getByText(ANSWER).waitFor({ timeout: 15000 });
  await gates(cy, "question", "phone");
  const r = await apiAs(cy.page, "GET", `/questions/${st.qid}`);
  st.pid = r.body.answers.find((a) => a.body === ANSWER)?.id;
  check(st.pid, "answer not found");
});
await step("the asker sees an anonymous answer and is notified, without the writer's name", async () => {
  const r = await apiAs(bea.page, "GET", `/questions/${st.qid}`);
  const a = r.body.answers.find((x) => x.id === st.pid);
  check(a && a.author.user_id === null && a.author.display_name === "Anonymous member", `author leaked: ${JSON.stringify(a?.author)}`);
  check(!JSON.stringify(r.body).includes(P.cy.name) && !JSON.stringify(r.body).includes(cy.id), "cy's name or id in the thread");
  const n = await apiAs(bea.page, "GET", "/notifications");
  const items = Array.isArray(n.body) ? n.body : n.body?.items ?? [];
  const note = items.find((x) => x.kind === "questions.answer");
  check(note, `no answer notification (${items.map((x) => x.kind).join(",")})`);
  check(!JSON.stringify(note).includes(P.cy.name) && !JSON.stringify(note).includes(ANSWER), "notification quotes the answer or names the writer");
});
await both(bea, "Hot list shows the community question", `/questions?c=${SLUG}`, "community-list", async (page) => {
  await page.getByRole("heading", { level: 2, name: TITLE }).waitFor({ timeout: 15000 });
});

await flow("admin removes and restores an answer", "desktop", async () => {
  const { page } = ada;
  await setSize(ada, "desktop");
  await page.goto(`${WEB}/questions/${st.qid}`);
  const post = page.locator(`#p-${st.pid}`);
  // Admin tools sit in the answer's "More actions" sheet; Remove asks for a reason, then to confirm.
  const tools = async () => { await post.getByRole("button", { name: "More actions for this answer" }).click(); return page.getByRole("dialog"); };
  const closeSheet = async () => { await page.keyboard.press("Escape"); await page.getByRole("dialog").waitFor({ state: "detached" }); };
  let sheet = await tools();
  await sheet.getByRole("button", { name: "Remove", exact: true }).click();
  await sheet.getByLabel(/Reason/).fill("Walk check");
  await sheet.getByRole("group", { name: "Remove" }).getByRole("button", { name: "Remove", exact: true }).click();
  await sheet.getByRole("button", { name: "Yes, remove" }).click();
  await sheet.getByText(`Removed from a/${SLUG}.`).waitFor({ timeout: 15000 });
  await closeSheet();
  await post.getByText(/Only you and the other admins see it/).waitFor({ timeout: 15000 });
  const seen = await apiAs(bea.page, "GET", `/questions/${st.qid}`);
  check(!seen.body.answers.some((x) => x.id === st.pid), "a removed answer is still shown to members");
  sheet = await tools();
  await sheet.getByRole("button", { name: "Restore" }).click();
  await sheet.getByText("Restored.").waitFor({ timeout: 15000 });
  await closeSheet();
  sheet = await tools();
  await sheet.getByRole("button", { name: "Remove", exact: true }).waitFor({ timeout: 15000 });
  await closeSheet();
  await gates(ada, "question-admin", "desktop");
});
await flow("admin bans the anonymous writer", "phone", async () => {
  const { page } = ada;
  await setSize(ada, "phone");
  await page.goto(`${WEB}/questions/${st.qid}`);
  const post = page.locator(`#p-${st.pid}`);
  await post.getByRole("button", { name: "More actions for this answer" }).click();  // admin tools are in this sheet
  const sheet = page.getByRole("dialog");
  await sheet.getByRole("button", { name: `Ban from a/${SLUG}` }).click();
  await sheet.getByLabel(/Reason/).fill("Walk check ban");
  await gates(ada, "question-admin", "phone");
  await sheet.getByRole("group", { name: "Ban writer" }).getByRole("button", { name: "Ban", exact: true }).click();
  await sheet.getByRole("button", { name: "Yes, ban" }).click();
  await sheet.getByText(`can no longer post in a/${SLUG}`).waitFor({ timeout: 15000 });
  await page.keyboard.press("Escape");
  const bans = await apiAs(ada.page, "GET", `/questions/communities/${SLUG}/bans`);
  check(bans.body.items.length === 1 && bans.body.items[0].display_name === "Anonymous member", `ban list: ${JSON.stringify(bans.body)}`);
  check(!JSON.stringify(bans.body).includes(cy.id) && !JSON.stringify(bans.body).includes(P.cy.name), "ban list names the anonymous writer");
});
await both(ada, "manage page", `/questions/communities/${SLUG}`, "community-manage", async (page) => {
  await page.getByRole("heading", { name: `Manage a/${SLUG}` }).waitFor({ timeout: 15000 });
  await page.getByText("Anonymous member").waitFor();
});
await step("the banned member can read but not answer or vote", async () => {
  const r = await apiAs(cy.page, "POST", `/questions/${st.qid}/posts`, { body: "Trying again after the ban", kind: "answer" });
  check(r.status === 403, `banned member could answer (${r.status})`);
  const v = await apiAs(cy.page, "PUT", `/questions/${st.qid}/vote`, { value: -1 });
  check(v.status === 403, `banned member could vote (${v.status})`);
  const g = await apiAs(cy.page, "GET", `/questions/${st.qid}`);
  check(g.status === 200, `banned member can't read (${g.status})`);
});
await flow("banned member sees why", "phone", async () => {
  const { page } = cy;
  await page.goto(`${WEB}/questions?c=${SLUG}`);
  await page.getByText(/banned you from posting here/).waitFor({ timeout: 15000 });
  await gates(cy, "community-banned", "phone");
});
await step("ada lifts the ban", async () => {
  const bans = await apiAs(ada.page, "GET", `/questions/communities/${SLUG}/bans`);
  const r = await apiAs(ada.page, "DELETE", `/questions/communities/${SLUG}/bans/${bans.body.items[0].ban_id}`);
  check(r.status === 204, `unban ${r.status}`);
});
await step("AI agents and signed-out visitors can't read Questions", async () => {
  const r = await fetch(`${API}/v1/questions`);
  check(r.status === 401 || r.status === 403, `signed-out read got ${r.status}`);
});

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} steps passed`);
for (const f of failed) console.log(`  failed: ${f.name}: ${f.why}`);
console.log("\nflow x viewport:");
for (const [name, v] of Object.entries(table)) console.log(`  ${name.padEnd(52)} phone ${v.phone ?? "-   "}  desktop ${v.desktop ?? "-"}`);
console.log("\nUI gates by screen:");
for (const [name, v] of Object.entries(gateTable)) console.log(`  ${name.padEnd(28)} phone: ${v.phone ?? "-"} | desktop: ${v.desktop ?? "-"}`);
console.log("\nconsole errors, page errors and failed requests by screen:");
for (const [s, list] of Object.entries(errorsByScreen)) for (const e of [...new Set(list)]) console.log(`  ${s}: ${e}`);
writeFileSync(`${SHOTS}/questions-summary.json`, JSON.stringify({ run: RUN, results, table, gateTable, errorsByScreen }, null, 1));
await browser.close();
process.exit(failed.length);
