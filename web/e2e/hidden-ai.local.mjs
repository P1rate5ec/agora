// Walks the switched-off AI features in Chromium against the REAL API (every module on, SQLite, fake chat and AI) as
// three members and an admin. Run it with scripts/hidden_ai.sh, which starts both servers and sets the variables.
//   AGORA_WALK_WEB, AGORA_WALK_API, AGORA_WALK_RECEIVER_PORT, AGORA_WALK_SHOTS, MCP_PY, PLAYWRIGHT_MODULE
// Screenshots are written at 390 and 1280 px wide, 2x. Exit code = number of failed steps. Skipped without the variables.
import { spawn } from "node:child_process";
import { createHmac, timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";

const env = process.env;
const WEB = env.AGORA_WALK_WEB;
const API = env.AGORA_WALK_API;
const RECV = Number(env.AGORA_WALK_RECEIVER_PORT);
const SHOTS = env.AGORA_WALK_SHOTS;
if (!(WEB && API && RECV && SHOTS)) {
  console.log("SKIP: run scripts/hidden_ai.sh");
  process.exit(0);
}
const require = createRequire(import.meta.url);
const { chromium } = require(env.PLAYWRIGHT_MODULE || "playwright");
const HERE = dirname(fileURLToPath(import.meta.url));
const ONLY = env.AGORA_WALK_ONLY ? new RegExp(env.AGORA_WALK_ONLY) : null;

const results = [];
const problems = [];
const st = {};
const check = (c, m) => { if (!c) throw new Error(m); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, what, ms = 20000) {
  const end = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    check(Date.now() < end, `timed out waiting for ${what}`);
    await sleep(300);
  }
}

// ---- members ----------------------------------------------------------------------------------------------------
const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });
const members = [];
async function member(name, id, roles = "") {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
  const page = await context.newPage();
  const m = { name, id, roles, context, page, token: `dev:${id}${roles ? `:${roles}` : ""}` };
  const watch = (page) => {
    page.on("pageerror", (e) => problems.push(`[${name}] page error on ${page.url()}: ${e.message.slice(0, 200)}`));
    // Features behind their own extra switch answer 404 when the app asks whether they are there.
    const probe = /\/v1\/(rulebooks|grantshelf|folklore|labrefs|humanhand|coopmodel)\//;
    page.on("console", (c) => { if (c.type() === "error" && !probe.test(c.location().url ?? "")) problems.push(`[${name}] console on ${new URL(page.url()).pathname}: ${c.text().includes("Failed to load resource") ? `${c.text().slice(26)} ${c.location().url}` : c.text().slice(0, 2500)}`); });
    page.on("response", (r) => { if (r.url().startsWith(API) && r.status() >= 500) problems.push(`[${name}] ${r.status()} ${r.request().method()} ${r.url()}`); });
    page.setDefaultTimeout(30000);
    page.on("crash", () => { m.crashed = true; console.log(`     (the ${name} tab crashed)`); });
  };
  watch(page);
  m.revive = async () => {
    const at = m.page.url();
    await m.page.close().catch(() => {});
    m.page = await context.newPage();
    m.crashed = false;
    m.watch(m.page);
    await signIn(m);
    console.log(`     (${name} signed in again after ${at})`);
  };
  m.watch = watch;
  members.push(m);
  return m;
}

async function api(m, method, path, body) {
  const r = await fetch(`${API}/v1${path}`, {
    method, headers: { Authorization: `Bearer ${m.token}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  return { status: r.status, body: await r.json().catch(() => null) };
}
async function must(m, method, path, body) {
  const r = await api(m, method, path, body);
  check(r.status < 300, `${method} ${path} -> ${r.status} ${JSON.stringify(r.body).slice(0, 200)}`);
  return r.body;
}
const harness = async (path, body) => (await fetch(`${API}/_harness/${path}`, body
  ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined)).json();
const chatTexts = async () => (await harness("chat")).map((m) => String(m.text));
/** Every message so far, keyed by where it is: the list is grouped by conversation, not in time order. */
const chatRows = async () => {
  const n = {};
  return (await harness("chat")).map((m) => ({ key: `${m.conversation}#${(n[m.conversation] = (n[m.conversation] ?? 0) + 1)}`, text: String(m.text) }));
};
const say = (m, text, topic = "general") => harness("chat", { user_id: m.id, group_id: st.group, text, topic, mentioned_user_ids: [] });

async function go(m, path) {
  await m.page.goto(`${WEB}${path}`, { waitUntil: "domcontentloaded", timeout: 180000 });
}

async function signIn(m) {
  // A dev server compiles on first visit: wait for the page to be alive before using the form, and try again if the
  // browser submitted it itself.
  for (let i = 0; i < 3; i++) {
    await go(m, "/signin");
    await m.page.waitForLoadState("networkidle", { timeout: 180000 });
    await m.page.locator("form input").first().fill(m.roles ? `${m.id}:${m.roles}` : m.id);
    await m.page.locator("form button[type=submit]").first().click();
    const left = await m.page.waitForURL((u) => !u.pathname.startsWith("/signin"), { timeout: 30000 }).then(() => true, () => false);
    if (left) return;
  }
  throw new Error(`${m.name} could not sign in`);
}

/** Screenshots of the page as it is, on a phone and on a desktop; reports sideways scrolling on the phone. */
async function shot(m, name) {
  const { page } = m;
  await page.addStyleTag({ content: "nextjs-portal{display:none!important}" });
  for (const [label, width, height] of [["phone", 390, 844], ["desktop", 1280, 900]]) {
    await page.setViewportSize({ width, height });
    await sleep(500);
    if (label === "phone") {
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (extra > 1) problems.push(`${name}: scrolls sideways by ${extra}px on a phone`);
      const raw = await page.evaluate(() => (document.querySelector("main")?.innerText ?? "")
        .match(/\b(u|g|ag|appr|bot|dlv|skv|skl)_[a-z0-9]{8,}|\bundefined\b|\[object Object\]|\bNaN\b/g));
      if (raw) problems.push(`${name}: shows ${[...new Set(raw)].slice(0, 3).join(", ")}`);
    }
    const tall = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width, height: Math.min(4500, Math.max(height, tall)) });
    await sleep(200);
    await page.screenshot({ path: join(SHOTS, `${name}-${label}.png`), fullPage: tall > 4500 });
  }
  await page.setViewportSize({ width: 1280, height: 900 });
}

/** Kit Select: a combobox button that opens a listbox. */
async function choose(page, combo, label) {
  await combo.click();
  const list = page.locator(`[id="${await combo.getAttribute("aria-controls")}"]`);
  await list.getByRole("option", { name: label }).click();
}
async function confirm(scope, label, yes) {
  await scope.getByRole("button", { name: label, exact: true }).click();
  await scope.getByRole("button", { name: yes, exact: true }).click();
}

async function step(name, fn) {
  if (ONLY && !ONLY.test(name) && !name.startsWith("setup")) return;
  for (const m of members) if (m.crashed) await m.revive();
  try {
    await fn();
    results.push({ name, ok: true });
    console.log(`PASS ${name}`);
  } catch (e) {
    results.push({ name, ok: false });
    const slug = name.replace(/[^a-z0-9]+/gi, "-").slice(0, 40);
    for (const m of members) await m.page.screenshot({ path: join(SHOTS, `FAIL-${slug}-${m.name}.png`), fullPage: true }).catch(() => {});
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 6).join(" | ")}`);
    if (name.startsWith("setup")) process.exit(1);
  }
}

// ---- the receiver a third-party bot's owner would run -----------------------------------------------------------
const hooks = [];
const receiver = createServer((req, res) => {
  const chunks = [];
  req.on("data", (c) => chunks.push(c));
  req.on("end", () => {
    const body = Buffer.concat(chunks);
    const ts = String(req.headers["x-agora-timestamp"] ?? "");
    const sent = String(req.headers["x-agora-signature"] ?? "").split(",");
    const want = st.secret ? Buffer.from("sha256=" + createHmac("sha256", st.secret).update(`${ts}.`).update(body).digest("hex")) : null;
    const good = !!want && sent.some((s) => s.length === want.length && timingSafeEqual(Buffer.from(s), want));
    let data = {};
    try { data = JSON.parse(body.toString()); } catch { /* counted as received */ }
    hooks.push({ good, signatures: sent.length, data, delivery: req.headers["x-agora-delivery"] });
    res.writeHead(good ? 200 : 401, { "Content-Type": "application/json" });
    res.end(JSON.stringify(good ? { reply: "Quiz bot here. What limits water uptake in dry soil?" } : {}));
  });
});
await new Promise((r) => receiver.listen(RECV, "127.0.0.1", r));

// ---- the outside AI app (official MCP Python SDK) ----------------------------------------------------------------
function startMcp(url) {
  const child = spawn(env.MCP_PY || "python3", [join(HERE, "../../scripts/hidden_ai_mcp.py"), url], { stdio: ["pipe", "pipe", "pipe"] });
  const queue = [];
  const waiting = [];
  let err = "";
  child.stderr.on("data", (d) => { err = (err + d).slice(-2000); });
  createInterface({ input: child.stdout }).on("line", (l) => {
    let v;
    try { v = JSON.parse(l); } catch { return; }
    (waiting.shift() ?? ((x) => queue.push(x)))(v);
  });
  child.on("exit", () => (waiting.shift() ?? (() => {}))({ error: true, text: `the AI app stopped: ${err}` }));
  const next = (ms = 60000) => new Promise((resolve, reject) => {
    if (queue.length) return resolve(queue.shift());
    const t = setTimeout(() => reject(new Error(`no answer from the AI app: ${err}`)), ms);
    waiting.push((v) => { clearTimeout(t); resolve(v); });
  });
  return { child, next, call: async (tool, args = {}) => { child.stdin.write(`${JSON.stringify({ tool, args })}\n`); return next(); } };
}

// ---- walk ------------------------------------------------------------------------------------------------------
const ada = await member("ada", "u_ada");
const bea = await member("bea", "u_bea");
const cal = await member("cal", "u_cal");
const admin = await member("admin", "u_admin", "admin,moderator");

await step("setup: four people sign in, connect, share a group that allows AI posts", async () => {
  for (const m of [ada, bea, cal, admin]) {
    await signIn(m);
    for (const [s, data] of [
      ["basics", { display_name: { ada: "Ada Moreno", bea: "Bea Tanaka", cal: "Cal Okonkwo", admin: "Sam Staff" }[m.name], bio: "Studies soil fungi." }],
      ["research", { fields: ["Ecology"], methods: ["Bayesian inference"], topics: ["soil fungi"] }],
      ["goals", { career_stage: "postdoc", goals: ["collaborator"] }],
      ["open", { open_questions: ["How do fungal networks respond to drought?"] }],
    ]) await must(m, "PUT", "/profile/onboarding", { step: s, data });
    const terms = (await must(m, "GET", "/account/me")).terms;
    if (terms?.needs_acceptance) await must(m, "POST", "/account/terms/accept", { version: terms.version });
  }
  for (const other of [bea, cal]) {
    const r = await must(other, "POST", "/requests", { to_user_id: ada.id, note: "Hello, I work on soil fungi too." });
    await must(ada, "POST", `/requests/${r.id}/accept`, {});
  }
  st.group = (await must(ada, "POST", "/groups", { name: "Soil Lab", description: "Fungal networks and drought" })).id;
  await must(ada, "PUT", `/groups/${st.group}/ai-policy`, { ai_policy: "post", confirm_post: true });
  for (const other of [bea, cal]) {
    await must(ada, "POST", `/groups/${st.group}/invites`, { user_id: other.id });
    const inv = await must(other, "GET", "/groups/invites/mine");
    const rows = inv.items ?? inv;
    await must(other, "POST", `/groups/invites/${rows[0].id ?? rows[0].invite_id}/accept`, {});
  }
});

await step("my-ai: turn AI on and set up the assistant in the browser", async () => {
  for (const m of [ada, bea, cal]) {
    await go(m, "/agents");
    const sw = m.page.getByRole("switch", { name: "Turn AI on for me" });
    await sw.click({ timeout: 120000 }); // the switch follows the server's answer
    await m.page.getByText("AI is on.").waitFor();
    await m.page.getByRole("button", { name: "Set up my assistant" }).click();
    await m.page.getByRole("heading", { name: "Ask for a draft" }).waitFor();
  }
  await shot(ada, "01-my-ai");
});

await step("brief: catch-up brief over the group's new messages", async () => {
  await say(bea, "I measured hyphal growth after ten days without rain. Growth halved.");
  await say(cal, "Which soil was that? Ours is sandy.");
  await go(ada, "/agents");
  await ada.page.getByRole("button", { name: "Write a brief" }).click();
  await ada.page.getByRole("region", { name: "Brief", exact: true }).waitFor();
  const sent = JSON.stringify((await harness("ai")).map((c) => c.messages));
  check(sent.includes("hyphal growth"), `the brief did not read the group's new message: ${sent.slice(0, 1500)}`);
  await shot(ada, "02-brief");
});

await step("draft: ask, edit on AI drafts, approve; the edited text is posted", async () => {
  await go(ada, "/agents");
  const p = ada.page;
  await choose(p, p.locator("#draft-group"), "Soil Lab");
  await p.getByLabel("What should it say?").fill("Ask who has drought data for sandy soil.");
  await p.getByRole("button", { name: "Draft it" }).click();
  await p.getByText("The draft is waiting in AI drafts.").waitFor();
  await go(ada, "/approvals");
  await p.getByLabel("Draft (you can change it)").fill("Who has drought data for sandy soil? Please share the sample size.");
  await shot(ada, "03-approval");
  await p.getByRole("button", { name: "Approve my version" }).click();
  await p.getByRole("button", { name: "Yes, approve" }).click();
  await p.getByText(/^Done:/).waitFor();
  await until(async () => (await chatTexts()).some((t) => t.includes("Who has drought data for sandy soil?")), "the post in chat");
});

await step("draft: reject; nothing is posted", async () => {
  await must(ada, "POST", "/agents/personal/drafts", { kind: "post", instructions: "Say hello.", group_id: st.group });
  const before = (await chatTexts()).length;
  await go(ada, "/approvals");
  await confirm(ada.page, "Reject", "Reject it");
  await ada.page.getByText("Rejected. Nothing was sent.").waitFor();
  check((await chatTexts()).length === before, "something was posted after reject");
  await ada.page.getByRole("tab", { name: "Decided" }).click();
  await ada.page.getByText("Rejected", { exact: true }).waitFor();
});

await step("prescreen: compare notes with a connection and read the report", async () => {
  await go(ada, "/agents");
  const p = ada.page;
  await p.getByRole("button", { name: "Add Bea Tanaka" }).click();
  await p.getByRole("button", { name: "Start", exact: true }).click();
  await p.getByText("Looks worth a talk.").waitFor({ timeout: 40000 });
  await p.getByText("Read the exchange").click();
  await shot(ada, "04-prescreen");
  await go(bea, "/agents");
  await bea.page.getByRole("button", { name: /Read the report with Ada/ }).click();
  await bea.page.getByRole("region", { name: /Report with Ada/ }).getByText("Looks worth a talk.").waitFor();
});

await step("study room: two other owners are asked, accept, and it runs to a summary", async () => {
  await go(ada, "/agents/rooms");
  const p = ada.page;
  await p.getByLabel("Room name").fill("Drought models");
  await p.getByLabel("Question to work on").fill("Which drought measure should we compare across sites?");
  await p.getByRole("button", { name: "Add Bea Tanaka" }).click();
  await p.getByRole("button", { name: "Add Cal Okonkwo" }).click();
  await p.getByLabel("Rounds at most (1 to 5)").fill("2");
  await p.getByRole("button", { name: "Create room" }).click();
  await p.waitForURL(/\/agents\/rooms\/[^/]+$/);
  st.room = new URL(p.url()).pathname;
  await shot(ada, "05-room-waiting");
  for (const m of [bea, cal]) {
    await go(m, "/agents/rooms");
    await m.page.getByRole("button", { name: "Accept", exact: true }).click();
    await m.page.getByText("Your assistant joined the room.").waitFor();
  }
  await shot(cal, "06-room-invite-accepted");
  await go(ada, st.room);
  await p.getByRole("button", { name: "Run to the end" }).click();
  await p.getByRole("heading", { name: "Summary" }).waitFor({ timeout: 60000 });
  await shot(ada, "07-room-summary");
  await go(bea, st.room);
  await bea.page.getByRole("heading", { name: "Summary" }).waitFor();
});

await step("group assistant: on, ask, answer in chat when mentioned, off, refused, on again", async () => {
  await go(ada, `/chats/${st.group}`);
  const p = ada.page;
  const sw = p.getByRole("switch", { name: "Assistant in this group" });
  await sw.click(); // the switch follows the server's answer
  await p.getByLabel("Ask the assistant").fill("What did we measure so far?");
  await p.getByRole("button", { name: "Ask", exact: true }).click();
  await p.getByRole("region", { name: "Answer", exact: true }).waitFor();
  await shot(ada, "08-group-assistant");
  const before = (await chatTexts()).length;
  await say(bea, "@assistant summarize");
  await until(async () => (await chatTexts()).length > before + 1, "the assistant's reply in chat");
  await p.getByRole("switch", { name: "Assistant in this group" }).click();
  await p.getByText("The assistant is off.").first().waitFor();
  const off = await api(bea, "POST", `/agents/groups/${st.group}/ask`, { text: "hello" });
  check(off.status >= 400 && off.status < 500 && typeof off.body.detail === "string", `ask while off: ${off.status}`);
  await go(bea, `/chats/${st.group}`);
  await bea.page.getByText("The assistant is off. A group admin can turn it on.").waitFor();
  await shot(bea, "09-group-assistant-off");
  await go(ada, `/chats/${st.group}`);
  await p.getByRole("switch", { name: "Assistant in this group" }).click();
  await p.getByLabel("Ask the assistant").waitFor();
});

const BUILTINS = [
  { name: /Matcher/, command: "/match someone who works on drought", expect: /./, dm: true },
  { name: /Paper of the day/i, command: "/paper", expect: /./ },
  { name: /arXiv/i, command: "/arxiv add drought", list: "/arxiv list", expect: /drought/i },
  { name: /Reading group/i, command: "/rg propose Fungal networks and drought", expect: /./ },
  { name: /Skill Swap/i, command: "/swap offer soil sampling", list: "/swap list", expect: /sampling/i },
];

await step("bots: add every built-in bot, save a setting, and each answers its command", async () => {
  await go(ada, `/chats/${st.group}`);
  const p = ada.page;
  const dir = await must(ada, "GET", "/bots/directory");
  const names = dir.filter((b) => b.kind === "builtin").map((b) => b.name);
  check(names.length === BUILTINS.length, `built-ins: ${names.join(", ")}`);
  for (const name of names) {
    await p.getByRole("button", { name: "Add a bot" }).click();
    await p.getByRole("button", { name: `Choose ${name}` }).click();
    if (name === names[0]) await shot(ada, "10-add-bot");
    await p.getByRole("button", { name: "Add to group" }).click();
    await p.getByText(`${name} was added`).first().waitFor();
    await p.locator(`li[aria-label="${name}"]`).waitFor();
  }
  const installed = await must(ada, "GET", `/bots/groups/${st.group}`);
  for (const b of installed.filter((x) => x.settings_schema.length)) {
    const card = p.locator(`li[aria-label="${b.name}"]`);
    await card.getByRole("button", { name: "Settings", exact: true }).click();
    const dialog = p.getByRole("dialog");
    const box = dialog.locator("textarea, input[type=text], input:not([type])").first();
    if (await box.count()) await box.fill("drought");
    await dialog.getByRole("button", { name: "Save settings" }).click();
    await p.getByText("Settings saved").first().waitFor();
    await dialog.waitFor({ state: "hidden" });
  }
  await shot(ada, "11-group-bots");
  for (const spec of BUILTINS) {
    for (const command of [spec.command, spec.list].filter(Boolean)) {
      const before = new Set((await chatRows()).map((r) => r.key));
      const fresh = async () => (await chatRows()).filter((r) => !before.has(r.key));
      await say(bea, command);
      await until(async () => (await fresh()).length > 1, `an answer to ${command}`); // the command itself is the first
      await sleep(1500); // let a command that posts more than once finish before the next one
      const got = (await fresh()).map((r) => r.text).filter((t) => t !== command).join("\n");
      console.log(`     ${command} -> ${got.replace(/\s+/g, " ").slice(0, 110)}`);
      check(!/went wrong|Traceback|Error:/i.test(got), `${command}: ${got}`);
      if (command === (spec.list ?? spec.command)) check(spec.expect.test(got), `${command} answered: ${got}`);
    }
  }
});

await step("bot: create a third-party bot, send a test, the receiver checks the signature", async () => {
  await go(ada, "/bots");
  const p = ada.page;
  await p.getByRole("button", { name: "Create a bot" }).click();
  await p.getByLabel("Bot name").fill("Quiz Owl");
  await p.getByLabel("Webhook address").fill("https://bot.example.org/agora");
  await p.getByLabel("Description").fill("Asks the group one question at a time.");
  await p.getByLabel("Commands (optional)").fill("/quizme");
  await p.getByLabel(/List it in the directory/).check();
  await p.getByRole("button", { name: "Create bot" }).click();
  st.secret = await p.getByLabel("Secret to copy").inputValue();
  await shot(ada, "12-bot-created");
  await p.getByRole("link", { name: "Open Quiz Owl to send a test" }).click();
  await p.getByRole("button", { name: "Send a test" }).click();
  await p.getByText(/: Delivered/).first().waitFor();
  check(hooks.length === 1 && hooks[0].good, "the test delivery's signature did not verify");
  st.botPath = new URL(p.url()).pathname;
});

await step("bot: install in the group, it is addressed, its reply is posted", async () => {
  await go(ada, `/chats/${st.group}`);
  const p = ada.page;
  await p.getByRole("button", { name: "Add a bot" }).click();
  await p.getByRole("button", { name: "Choose Quiz Owl" }).click();
  await p.getByRole("button", { name: "Add to group" }).click();
  await p.locator('li[aria-label="Quiz Owl"]').waitFor();
  const n = hooks.length;
  await say(bea, "/quizme soil");
  await until(async () => hooks.length > n, "the delivery");
  check(hooks.at(-1).good, "bad signature");
  check(!JSON.stringify(hooks.at(-1).data).includes("u_bea"), "the bot was given the member's account id");
  await until(async () => (await chatTexts()).some((t) => t.includes("Quiz bot here")), "the bot's reply in chat");
});

await step("bot: rotate the secret (both sign during the overlap) and read the delivery log", async () => {
  await go(ada, st.botPath);
  const p = ada.page;
  await confirm(p, "New secret", "Make it");
  const fresh = await p.getByLabel("Secret to copy").inputValue();
  check(fresh && fresh !== st.secret, "no new secret");
  const old = st.secret;
  st.secret = fresh;
  await p.getByRole("button", { name: "Send a test" }).click();
  await until(async () => hooks.at(-1).signatures === 2, "two signatures");
  check(hooks.at(-1).good, "the new secret does not verify");
  st.secret = old;
  await p.getByRole("button", { name: "Send a test" }).click();
  const n = hooks.length;
  await until(async () => hooks.length > n, "the second test");
  check(hooks.at(-1).good, "the old secret stopped working during the overlap");
  st.secret = fresh;
  await p.getByRole("button", { name: "Refresh" }).click();
  await p.getByRole("list", { name: "Recent deliveries" }).waitFor();
  await shot(ada, "13-bot-deliveries");
});

await step("bot: a server that cannot be reached is shown as failing, in plain words", async () => {
  const b = await must(cal, "POST", "/bots", { name: "Offline Helper", webhook_url: "https://down.example.org/agora" });
  await go(cal, `/bots/${b.id}`);
  await cal.page.getByRole("button", { name: "Send a test" }).click();
  const list = cal.page.getByRole("list", { name: "Recent deliveries" });
  await list.getByText(/connect|reach|answer/i).first().waitFor();
  await shot(cal, "14-bot-failure");
});

await step("staff: review the listed bot and see AI limits", async () => {
  await go(admin, "/feature-queues?tab=bots");
  const p = admin.page;
  await p.getByText("Quiz Owl").first().waitFor({ timeout: 120000 });
  await shot(admin, "15-staff-bot-review");
  await p.getByRole("button", { name: "Accept Quiz Owl" }).click();
  await p.getByRole("dialog").getByRole("button", { name: "Accept", exact: true }).click();
  await until(async () => (await must(ada, "GET", "/bots/directory")).some((b) => b.name === "Quiz Owl" && b.review.state === "approved"), "the approval");
  await go(admin, "/feature-queues?tab=agents");
  await p.getByRole("heading", { name: /limit/i }).first().waitFor();
  await shot(admin, "16-staff-ai-limits");
});

await step("outside AI: connect with the MCP SDK through the consent screen", async () => {
  await go(bea, "/connect-ai");
  const p = bea.page;
  const link = p.getByRole("textbox", { name: "Your Agora link" });
  await link.waitFor({ timeout: 120000 });
  st.mcpUrl = await link.inputValue();
  await shot(bea, "17-connect-ai");
  st.ai = startMcp(st.mcpUrl);
  const first = await st.ai.next();
  check(first.open, `the AI app did not ask to sign in: ${JSON.stringify(first).slice(0, 400)}`);
  await p.goto(first.open, { timeout: 180000 });
  await p.getByRole("heading", { name: /Connect Walk Desktop Assistant/ }).waitFor({ timeout: 120000 });
  await shot(bea, "18-consent");
  await p.getByRole("button", { name: "Allow" }).click();
  const ready = await st.ai.next();
  check(ready.ready?.includes("whoami"), `not connected: ${JSON.stringify(ready).slice(0, 400)}`);
  console.log(`     tools: ${ready.ready.join(", ")}`);
});

await step("outside AI: the owner picks the group; it reads and drafts; the owner approves", async () => {
  const p = bea.page;
  await go(bea, "/connect-ai");
  await p.getByRole("button", { name: "Groups it can use: Walk Desktop Assistant" }).click();
  const soil = p.getByRole("group", { name: "Soil Lab" });
  for (const level of [/^Read/, /^Draft/]) {
    await soil.getByRole("checkbox", { name: level }).check();
    await p.getByText("Saved for Soil Lab.").waitFor();
  }
  await until(async () => (await must(bea, "GET", "/byoagent/connections"))[0]?.groups?.[0]?.scopes?.length >= 2, "the group access");
  await shot(bea, "19-ai-groups");
  const groups = await st.ai.call("list_my_groups");
  check(!groups.error && groups.text.includes("Soil Lab"), `list_my_groups: ${groups.text}`);
  const read = await st.ai.call("read_group_messages", { group_id: st.group });
  check(!read.error && read.text.includes("hyphal"), `read_group_messages: ${read.text.slice(0, 300)}`);
  const draft = await st.ai.call("draft_group_post", { group_id: st.group, text: "Draft from my own AI: shall we pool our drought data?" });
  check(!draft.error, `draft_group_post: ${draft.text}`);
  check(!(await chatTexts()).some((t) => t.includes("pool our drought data")), "the draft was posted without approval");
  await go(bea, "/approvals");
  await p.getByText("an AI app you connected").waitFor();
  await shot(bea, "20-ai-app-draft");
  await p.getByRole("button", { name: "Approve", exact: true }).click();
  await p.getByRole("button", { name: "Yes, approve" }).click();
  await p.getByText(/^Done:/).waitFor();
  await until(async () => (await chatTexts()).some((t) => t.includes("pool our drought data")), "the approved post");
});

await step("outside AI: the group admin removes it, then the owner disconnects it", async () => {
  await go(ada, `/chats/${st.group}/manage`);
  const p = ada.page;
  await p.getByRole("button", { name: /AI policy/ }).click();
  const panel = p.getByRole("region", { name: "Members' connected AI" });
  await panel.getByText("Walk Desktop Assistant").first().waitFor();
  await shot(ada, "21-group-admin-ai");
  await confirm(panel, "Remove", "Yes, remove");
  await panel.getByText("No member has let their own AI into this group.").waitFor();
  const read = await st.ai.call("read_group_messages", { group_id: st.group });
  check(read.error, `still readable after removal: ${read.text.slice(0, 200)}`);
  await go(bea, "/connect-ai");
  await confirm(bea.page, "Disconnect", "Yes, disconnect");
  await bea.page.getByText(/No app is connected yet/).waitFor();
  const who = await st.ai.call("whoami").catch((e) => ({ error: true, open: false, text: e.message }));
  check(who.error || who.open, `still works after disconnect: ${JSON.stringify(who).slice(0, 200)}`);
});
st.ai?.child.kill();

await step("signed skill: key, write, test, sign and publish in the browser", async () => {
  const p = ada.page;
  await go(ada, "/signed-skills?tab=key");
  await p.getByLabel(/^Passphrase \(/).fill("walk-passphrase-only-1", { timeout: 120000 });
  await p.getByLabel("Repeat the passphrase").fill("walk-passphrase-only-1");
  await p.getByRole("button", { name: "Create signing key" }).click();
  await p.getByRole("button", { name: "Download backup" }).waitFor({ timeout: 60000 });
  await shot(ada, "22-skill-key");
  await go(ada, "/signed-skills/new");
  await p.getByLabel("Name", { exact: true }).fill("Report sample sizes");
  await p.getByLabel("What it is for").fill("Keeps answers about field data honest.");
  await p.getByLabel("Instructions for the assistant").fill("When asked about field data, always tell the reader to state the sample size.");
  await p.getByLabel("Question to ask").fill("We compared two plots. What should the note say?");
  await p.getByLabel("The answer must contain").fill("sample size");
  await shot(ada, "23-skill-write");
  await p.getByRole("button", { name: "Save draft" }).click();
  await p.waitForURL(/\/signed-skills\/(?!new)[^/?]+/);
  st.skillPath = new URL(p.url()).pathname;
  await p.getByRole("button", { name: "Run the tests" }).click();
  const agree = p.getByRole("button", { name: "Agree and run the tests" });
  await agree.or(p.getByText("All tests passed")).first().waitFor();
  if (await agree.count()) await agree.click();
  await p.getByText("All tests passed").waitFor();
  await shot(ada, "24-skill-tested");
  await p.getByRole("button", { name: "Sign and publish" }).first().click();
  const sheet = p.getByRole("dialog");
  await sheet.getByLabel("Passphrase of your signing key").fill("walk-passphrase-only-1");
  await sheet.getByRole("button", { name: "Sign and publish" }).click();
  await p.getByRole("heading", { name: "Use it" }).waitFor({ timeout: 60000 });
});

await step("signed skill: install into the group; the assistant gets it (not as system text)", async () => {
  const p = ada.page;
  await go(ada, st.skillPath);
  const form = p.getByRole("form", { name: "Install this skill" });
  await choose(p, form.locator("#inst-place"), "Soil Lab");
  await form.getByRole("button", { name: "Install" }).click();
  await p.getByText(/is now used in Soil Lab|In use in Soil Lab/).first().waitFor();
  await shot(ada, "25-skill-installed");
  await go(bea, `/chats/${st.group}`);
  await bea.page.getByText(/Added skills: Report sample sizes/).waitFor();
  const before = (await harness("ai")).length;
  await bea.page.getByLabel("Ask the assistant").fill("How should we report our plots?");
  await bea.page.getByRole("button", { name: "Ask", exact: true }).click();
  await bea.page.getByRole("region", { name: "Answer", exact: true }).waitFor();
  await shot(bea, "26-assistant-with-skill");
  const calls = (await harness("ai")).slice(before);
  check(calls.some((c) => JSON.stringify(c.messages).includes("state the sample size")), "the skill did not reach the assistant");
  check(!calls.some((c) => c.system.includes("state the sample size")), "the skill text is in the system prompt");
});

st.ai?.child.kill();
await browser.close();
receiver.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} steps passed`);
console.log(`PROBLEMS (${new Set(problems).size}):\n${[...new Set(problems)].join("\n")}`);
process.exit(failed);
