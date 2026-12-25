// Chats inside Agora against the REAL chat engine and sign-in server, behind the production edge files. Run by
// scripts/live_embed.sh (which starts everything and sets the variables below); skipped (exit 0) without them.
//   EMBED_HTTPS_PORT (the edge on 127.0.0.1), EMBED_IDS (json: chat ids of ada, bea, lin and the group's channel),
//   EMBED_PASSWORD, EMBED_SHOTS (screenshot folder), AGORA_SMOKE_CHROMIUM (optional browser)
//   EMBED_BROWSERS="chromium webkit firefox": the phone walk also in other engines Playwright has installed (default chromium)
// Exit code = failed steps. The mocked twin (states that are hard to reach on a real engine) is chat-embed.mock.mjs.
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { mkdirSync, readFileSync } from "node:fs";

const env = process.env;
if (!env.EMBED_HTTPS_PORT || !env.EMBED_IDS) {
  console.log("SKIP: needs the live harness (scripts/live_embed.sh)");
  process.exit(0);
}
const playwright = createRequire(import.meta.url)("playwright");
const { devices } = playwright;
const APP = "https://app.agora.test";
const CHAT = "https://chat.agora.test";
const IDS = JSON.parse(readFileSync(env.EMBED_IDS, "utf8"));
const SHOTS = env.EMBED_SHOTS || "/tmp/agora-embed/shots";
const GROUP = `narrow/channel/${IDS.group}`;
const ENGINE_NAME = /zulip/i;
mkdirSync(SHOTS, { recursive: true });

let passed = 0;
const failed = [];
let current = null; // the page to photograph when a step fails
async function step(name, fn) {
  const t0 = Date.now();
  try {
    await fn();
    passed += 1;
    console.log(`PASS ${name} (${Date.now() - t0} ms)`);
  } catch (e) {
    failed.push(name);
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 3).join(" | ")}`);
    await current?.screenshot({ path: `${SHOTS}/fail-${failed.length}.png` }).catch(() => undefined);
    console.log(`  at ${current?.url()}; frames: ${current?.frames().slice(1).map((f) => f.url()).join(" ")}`);
  }
}
function check(cond, what) {
  if (!cond) throw new Error(what);
}
async function until(fn, what, ms = 30000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await fn().catch(() => false)) return;
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`timed out: ${what}`);
}

const chat = (p) => p.frames().find((f) => f.url().startsWith(CHAT));
const place = (p) => decodeURIComponent(new URL(chat(p)?.url() ?? CHAT).hash);
const openAt = (p, at) => p.goto(`${APP}/chats/open?at=${encodeURIComponent(at)}`);
const shot = (p, name) => p.screenshot({ path: `${SHOTS}/${name}.png` });
const chatUser = (p) => chat(p).evaluate(() => fetch("/json/users/me").then((r) => r.json()).then((u) => String(u.user_id)));
const dark = (p) => chat(p).evaluate(() => document.documentElement.classList.contains("dark-theme"));

/** Opened and shown. The engine's one-time "Continue" page (a member's first chat visit) is answered on the way. */
async function shown(p) {
  await p.locator('.cframe[data-view="shown"]').waitFor({ timeout: 90000 });
  const go = chat(p).getByRole("button", { name: "Continue" });
  if (await go.count()) {
    check(!ENGINE_NAME.test(await chat(p).evaluate(() => document.body.innerText)), "the first-visit page names the engine");
    await shot(p, `first-visit-${p.viewportSize().width}`);
    await go.click();
  }
  await until(() => chat(p).evaluate(() => {
    const boot = document.getElementById("app-loading");
    return !!document.querySelector("#compose") && (!boot || getComputedStyle(boot).display === "none");
  }), "the chat app is drawn", 60000);
}

async function signIn(p, who) {
  await p.goto(`${APP}/signin`);
  await p.getByRole("button", { name: /sign in|continue|log in/i }).first().click();
  await p.waitForURL(/id\.agora\.test/, { timeout: 60000 });
  await p.fill("#username", `embed-${who}`);
  if (!(await p.locator("#password").count())) await p.click("[type=submit]");
  await p.fill("#password", env.EMBED_PASSWORD);
  await p.click("#kc-login, [type=submit]");
  await p.waitForURL((u) => u.origin === APP && !/signin|callback/.test(u.pathname), { timeout: 60000 });
}

async function send(p, text) {
  const f = chat(p);
  const box = f.locator("#compose-textarea");
  if (!(await box.isVisible())) await f.locator("#left_bar_compose_reply_button_big, .compose-reply-button").first().click();
  await box.fill(text);
  await f.locator("#compose-send-button").click();
  await f.locator(".message_content", { hasText: text }).last().waitFor({ timeout: 30000 });
  // sent for real, not only drawn: the engine gives it back
  await until(() => f.evaluate((t) => fetch(`/json/messages?anchor=newest&num_before=20&num_after=0&apply_markdown=false&narrow=[]`)
    .then((r) => r.json()).then((d) => d.messages.some((m) => m.content === t)), text), "the engine has the message");
}

/** Everything a member can see or hear read out: text, title, labels, placeholders, images. */
const spoken = (f) => f.evaluate(() => [document.title, document.body.innerText,
  ...[...document.querySelectorAll("[aria-label],[title],[alt],[placeholder],[data-tippy-content]")].filter((e) => e.checkVisibility())
    .flatMap((e) => ["aria-label", "title", "alt", "placeholder", "data-tippy-content"].map((a) => e.getAttribute(a) ?? ""))].join("\n"));

const MAP = `MAP *.agora.test:443 127.0.0.1:${env.EMBED_HTTPS_PORT}, MAP other.example 127.0.0.1`;
const browser = await playwright.chromium.launch({ executablePath: env.AGORA_SMOKE_CHROMIUM || undefined,
  args: ["--no-proxy-server", `--host-resolver-rules=${MAP}`] });

// ---- desktop
const desk = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 }, colorScheme: "dark" });
const page = current = await desk.newPage();
page.setDefaultTimeout(45000);
const wentTo = [];
page.on("framenavigated", (f) => { if (f !== page.mainFrame()) wentTo.push(f.url()); });

await step("sign-in to Agora", () => signIn(page, "ada"));
if (failed.length) process.exit(1); // nothing below can work
await step("silent sign-in: the group opens in the frame without a sign-in screen", async () => {
  await openAt(page, GROUP);
  await shown(page);
  check(place(page).startsWith(`#${GROUP}`), `wrong conversation: ${place(page)}`);
  check((await chatUser(page)) === IDS.ada, "not Ada's chat account");
  check(!(await page.locator("#username").count()), "a sign-in form was shown");
  check(page.context().pages().length === 1, "a second tab opened");
  await chat(page).locator(".message_content", { hasText: "Chapter 5 notes" }).first().waitFor();
  await page.waitForTimeout(1500);
  await shot(page, "1-group-dark-1440");
});
if (failed.length) process.exit(1);
await step("the page parts embed.js relies on are there", async () => {
  const f = chat(page);
  for (const css of ["#logout_form", "script[src='/agora-engine/embed.js']"]) check(await f.locator(css).count(), `missing ${css}`);
  check(await f.evaluate(() => document.body.classList.contains("hide-left-sidebar")), "the engine's side list is not folded");
  const login = await page.request.get(`https://127.0.0.1:${env.EMBED_HTTPS_PORT}/login/`, { headers: { host: "chat.agora.test" } }).catch(() => null);
  const html = login?.ok() ? await login.text() : await browser.newContext({ ignoreHTTPSErrors: true }).then(async (c) => {
    const p = await c.newPage();
    await p.goto(`${CHAT}/login/`);
    const h = await p.content();
    await c.close();
    return h;
  });
  check(/data-page-id="login-page"/.test(html), "the login page has no data-page-id=login-page");
  check(/class="[^"]*social_login_form/.test(html) && /name="next"/.test(html), "the login page has no sign-in form with next");
});
await step("theme: the chat follows Agora, also while open", async () => {
  check(await dark(page), "not dark while Agora is dark");
  await page.evaluate(() => { document.documentElement.dataset.theme = "light"; });
  await until(async () => !(await dark(page)), "light look");
  await page.waitForTimeout(600);
  await shot(page, "2-group-light-1440");
  await page.evaluate(() => { delete document.documentElement.dataset.theme; });
  await until(() => dark(page), "dark look again");
});
await step("send in the group", () => send(page, `Sent in the group ${Date.now()}`));
await step("no engine name or engine menu in the open chat", async () => {
  const f = chat(page);
  const clean = async (where) => {
    const t = await spoken(f);
    check(!ENGINE_NAME.test(t), `${where}: ...${t.match(/.{0,40}zulip.{0,40}/i)?.[0]}...`);
  };
  await clean("the open chat");
  // Agora's own navigation is around the frame: these are in the engine's page, and hidden (static/chat.css)
  for (const css of [".column-left .brand", ".header-main .brand", "#help-menu", "#gear-menu", ".top-messages-logo", ".bottom-messages-logo"]) {
    check(await f.locator(css).count(), `${css} is gone from the engine's page: look for its new name`);
    check(!(await f.evaluate((c) => [...document.querySelectorAll(c)].some((e) => e.checkVisibility()), css)), `${css} is visible`);
  }
  await f.locator("#personal-menu a").first().click();
  const menu = f.locator(".tippy-box", { has: f.locator(".popover-menu-list-item") }).first();
  await menu.waitFor();
  await clean("the personal menu");
  check(await f.locator(".logout_button").count(), "the log-out entry is gone from the engine's page");
  check(!(await f.locator(".logout_button").first().isVisible()), "the engine's log-out entry is visible");
  await shot(page, "3-personal-menu");
  await page.keyboard.press("Escape");
  await menu.waitFor({ state: "hidden" });
});
await step("the engine's own side list still opens from its button", async () => {
  const f = chat(page);
  await f.locator(".left-sidebar-toggle-button").first().click();
  await f.locator("#left-sidebar").waitFor({ state: "visible" });
  await shot(page, "4-side-list");
  await f.locator(".left-sidebar-toggle-button").first().click();
});
await step("direct chat from Agora's own list, without a reload", async () => {
  wentTo.length = 0;
  await page.locator(".copen-list").getByRole("link", { name: /^Open conversation: Bea Okafor/ }).click();
  await until(async () => /^#narrow\/dm\//.test(place(page)), "the direct chat opens");
  check(!wentTo.some((u) => !u.startsWith(`${CHAT}/#`)), `the frame reloaded: ${wentTo.join(" ")}`);
  await chat(page).locator(".message_content", { hasText: "intro chat with Bea" }).first().waitFor();
  await until(async () => (await page.locator(".copen-list [data-current]").count()) === 1, "the list marks the conversation");
  await shot(page, "5-direct-1440");
});
await step("reply in the direct chat", () => send(page, `Sent in the direct chat ${Date.now()}`));
await step("a link to an Agora page opens in Agora; back returns to the chat", async () => {
  await openAt(page, GROUP);
  await shown(page);
  await chat(page).locator(".message_content a", { hasText: "Agora page" }).first().click();
  await page.waitForURL(/\/discover/);
  check(desk.pages().length === 1, "a second tab opened");
  await page.goBack();
  await page.waitForURL(/chats\/open/);
});
await step("another site cannot show the chat in a frame", async () => {
  const server = createServer((_q, r) => { r.setHeader("content-type", "text/html"); r.end(`<iframe src="${CHAT}/"></iframe>`); });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const evil = await desk.newPage(); // the same browser, signed in to chat
  const said = [];
  evil.on("console", (m) => said.push(m.text()));
  await evil.goto(`http://other.example:${server.address().port}/`);
  await until(async () => said.some((t) => /frame-ancestors/.test(t)), "the browser reports the refusal", 15000);
  check(!evil.frames().some((f) => f.url().startsWith(CHAT)), "the chat loaded in another site's frame");
  await evil.close();
  server.close();
});
await step("sign-in gone everywhere: Agora asks, no sign-in page in the frame", async () => {
  // Agora's own session lives in this tab; the chat and sign-in cookies are gone
  await desk.clearCookies();
  await openAt(page, GROUP);
  await page.getByText("Sign in to your chats").waitFor({ timeout: 60000 });
  check(!page.frames().some((f) => f.url().startsWith("https://id.")), "the sign-in page is in a frame");
  await shot(page, "6-signin-needed");
});
await desk.close();

// ---- phones: Playwright's own descriptions (size, pixel ratio, touch, user agent)
async function phoneWalk(b, label, device, extra = {}) {
  const look = { ...device };
  delete look.defaultBrowserType;
  const ctx = await b.newContext({ ...look, ...extra, ignoreHTTPSErrors: true });
  const p = current = await ctx.newPage();
  p.setDefaultTimeout(45000);
  await step(`${label}: silent sign-in, the chat fills the screen`, async () => {
    await signIn(p, "bea");
    await openAt(p, GROUP);
    await shown(p);
    check((await chatUser(p)) === IDS.bea, "not Bea's chat account");
    const box = await p.locator("#chat-frame").boundingBox();
    const view = p.viewportSize();
    check(box.width >= view.width - 1 && box.height >= view.height * 0.75, `the chat is only ${box.width}x${box.height} of ${view.width}x${view.height}`);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(over <= 1, `Agora is ${over}px too wide`);
    const inner = await chat(p).evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(inner <= 1, `the chat is ${inner}px too wide`);
    await p.waitForTimeout(1500);
    await shot(p, `${label}-1-group`);
  });
  await step(`${label}: send by touch, the message box stays on screen`, async () => {
    await send(p, `Sent from ${label} ${Date.now()}`);
    const box = await chat(p).locator("#compose").boundingBox();
    check(box && box.y + box.height <= p.viewportSize().height + 1, "the message box is below the screen");
    await shot(p, `${label}-2-sent`);
  });
  await step(`${label}: direct chat from the Chats list`, async () => {
    await p.goto(`${APP}/chats`);
    await p.getByRole("link", { name: /^Open conversation: Ada Lovelace/ }).first().click();
    await p.waitForURL(/chats\/open/);
    await shown(p);
    await until(async () => /^#narrow\/dm\//.test(place(p)), "the direct chat is open");
    await p.waitForTimeout(1500);
    await shot(p, `${label}-3-direct`);
    check(!ENGINE_NAME.test(await spoken(chat(p))), "an engine name is visible");
  });
  await step(`${label}: another account's chat session is replaced`, async () => {
    // chat stays signed in as Bea while Agora and the sign-in server now know Ada
    const chatOnly = (await ctx.cookies()).filter((c) => c.domain.includes("chat."));
    await ctx.clearCookies();
    await ctx.addCookies(chatOnly);
    await p.goto(`${APP}/help`);
    await p.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
    await signIn(p, "ada");
    await openAt(p, GROUP);
    await shown(p);
    check((await chatUser(p)) === IDS.ada, "Ada sees the other account's chat");
  });
  await ctx.close();
}
await phoneWalk(browser, "pixel-7", devices["Pixel 7"], { colorScheme: "dark" });
await phoneWalk(browser, "iphone-15", devices["iPhone 15"], { colorScheme: "light" });
await browser.close();

for (const kind of (env.EMBED_BROWSERS ?? "").split(/\s+/).filter((k) => k && k !== "chromium")) {
  // These two cannot map names to a port: the machine must resolve *.agora.test to the edge itself.
  const b = await playwright[kind].launch().catch((e) => { console.log(`SKIP ${kind}: ${String(e.message).split("\n")[0]}`); return null; });
  if (!b) continue;
  await phoneWalk(b, `${kind}-iphone-15`, devices["iPhone 15"]);
  await b.close();
}
console.log(`\n${passed}/${passed + failed.length} steps passed; screenshots in ${SHOTS}`);
process.exit(failed.length);
