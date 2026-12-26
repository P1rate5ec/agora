// An open conversation inside Agora (/chats/open), in MOCK mode, with a small stand-in for the chat server. The stand-in
// serves the real infra/engine-brand/static/embed.js on pages shaped like the chat app's (its loading screen, sign-in
// form, sign-out form), so both ends of the frame conversation are the shipped code; only the chat app itself is fake.
//   cd web && NEXT_PUBLIC_API_MOCK=1 NEXT_PUBLIC_CHAT_EMBED=1 NEXT_PUBLIC_CHAT_URL=http://localhost:3990 npx next dev -p 3000
//   AGORA_SMOKE_WEB_URL=http://localhost:3000 NODE_PATH=<dir with playwright> node web/e2e/chat-embed.mock.mjs
// Env: AGORA_SMOKE_WEB_URL, AGORA_SMOKE_SHOTS, AGORA_SMOKE_CHROMIUM, CHAT_EMBED_PORT (3990, the port in
// NEXT_PUBLIC_CHAT_URL). Exit code = failed cases. The check against the real chat engine is described in docs/TESTING.md.
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { mkdirSync, readFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const PORT = Number(process.env.CHAT_EMBED_PORT || 3990);
const SHOTS = process.env.AGORA_SMOKE_SHOTS || "";
const EMBED = readFileSync(new URL("../../infra/engine-brand/static/embed.js", import.meta.url));
const ME = 12; // the mock member's chat id (src/lib/api/mock/chat.ts)
const GROUP = "narrow/channel/31-bayesian-methods-ab12cd34";
const DM = "narrow/dm/12,99-group";
const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };
const DESK = { viewport: { width: 1440, height: 900 } };

/** What the stand-in does next: who is signed in (0 = nobody), whether signing in works, whether frames are allowed. */
let mode = { user: ME, signin: "works", frames: true };
let loads = 0;

const page = (body) => `<!doctype html><html class="color-scheme-automatic"><head><meta charset="UTF-8">
<title>Chat</title><meta name="viewport" content="width=device-width, initial-scale=1">
<script src="/agora-engine/embed.js" data-app="${WEB}"></script>
<style>body{margin:0;padding:16px;font:16px sans-serif;background:#fff;color:#111}.dark-theme body{background:#16121f;color:#eee}
textarea{width:100%;box-sizing:border-box}</style></head><body>${body}</body></html>`;
const APP = page(`<div id="app-loading">Loading</div><h2 id="where"></h2>
<p>Notes: <a id="agora-link" href="${WEB}/groups" target="_blank">the group page</a></p>
<p><a id="other-chat" href="#${DM}">Direct message</a></p><textarea aria-label="Message"></textarea>
<form id="logout_form" method="post" action="/logout"></form>
<script>const w=()=>{document.getElementById("where").textContent=location.hash};w();addEventListener("hashchange",w);
setTimeout(()=>document.getElementById("app-loading").remove(),200)</script>`);
const LOGIN = page(`<div data-page-id="login-page"><form class="social_login_form" action="/accounts/login/">
<input type="hidden" name="next" value="/"><button>Sign in</button></form></div>`);

const server = createServer((req, res) => {
  const url = new URL(req.url, "http://x");
  const send = (type, body, code = 200) => {
    const guard = mode.frames ? { "content-security-policy": `frame-ancestors ${WEB}` }
      : { "x-frame-options": "DENY", "content-security-policy": "frame-ancestors 'none'" };
    res.writeHead(code, { "content-type": type, "cache-control": "no-store", ...guard });
    res.end(body);
  };
  const go = (to) => { res.writeHead(302, { location: to }); res.end(); };
  if (url.pathname === "/agora-engine/embed.js") return send("text/javascript", EMBED);
  if (url.pathname === "/json/users/me") return send("application/json", JSON.stringify({ user_id: mode.user }));
  if (url.pathname === "/logout") { mode.user = 0; return go("/login/"); }
  if (url.pathname === "/accounts/login/") {
    if (mode.signin === "works") mode.user = ME;
    return go(mode.signin === "works" ? url.searchParams.get("next") || "/" : "/login/");
  }
  if (url.pathname === "/login/") return send("text/html", LOGIN);
  if (url.pathname !== "/") return send("text/plain", "", 404);
  loads += 1;
  return mode.user ? send("text/html", APP) : go("/login/");
});

function check(cond, what) {
  if (!cond) throw new Error(what);
}
async function until(fn, what, ms = 20000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await fn().catch(() => false)) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`timed out: ${what}`);
}
const view = (p) => p.locator(".cframe").getAttribute("data-view");
const chat = (p) => p.frameLocator("#chat-frame");
const shown = (p) => until(async () => (await view(p)) === "shown", "the chat is shown");
const openAt = (p, place) => p.goto(`${WEB}/chats/open?at=${encodeURIComponent(place)}`);
async function fits(p) {
  const over = await p.evaluate(() => {
    const head = document.querySelector(".copen-head");
    return Math.max(document.documentElement.scrollWidth - document.documentElement.clientWidth, head ? head.scrollWidth - head.clientWidth : 0);
  });
  check(over <= 1, `something is ${over}px too wide`);
}
async function shot(p, name) {
  if (SHOTS) await p.screenshot({ path: `${SHOTS}/mock-${name}.png` });
}

const CASES = {
  "opens a conversation, switches without a reload, follows the theme": [DESK, {}, async (p) => {
    await openAt(p, GROUP);
    await shown(p);
    check((await chat(p).locator("#where").textContent()) === `#${GROUP}`, "wrong conversation");
    check(/^Chat: /.test(await p.locator("#chat-frame").getAttribute("title")), "the frame has no title");
    await fits(p);
    await shot(p, "1-desktop");
    const before = loads;
    await p.locator(".copen-list .inbox-row a", { hasNot: p.locator("[aria-current]") }).first().waitFor();
    await chat(p).locator("#other-chat").click();
    await until(async () => decodeURIComponent(p.url()).includes(DM), "the address follows the chat");
    await until(async () => (await p.locator(".copen-list .inbox-row[data-current]").count()) === 1, "the open conversation is marked");
    await p.locator(`.copen-list a[href*="${encodeURIComponent("narrow/channel/31")}"]`).first().click();
    await until(async () => (await chat(p).locator("#where").textContent()).includes("channel/31"), "the frame moves");
    check(loads === before, "switching reloaded the chat");
    for (const [theme, dark] of [["light", false], ["dark", true]]) {
      await p.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
      await until(async () => (await chat(p).locator("html").evaluate((h) => h.classList.contains("dark-theme"))) === dark, `${theme} look`);
    }
  }],
  "keyboard: skip link, then typing in the chat": [DESK, {}, async (p) => {
    await openAt(p, GROUP);
    await shown(p);
    await p.locator("a.skip-link", { hasText: "Skip to the conversation" }).focus();
    await p.keyboard.press("Enter");
    check((await p.evaluate(() => document.activeElement?.id)) === "chat-frame", "focus did not reach the chat");
    for (let i = 0; i < 6 && !(await chat(p).locator("textarea").evaluate((t) => t === document.activeElement)); i++) await p.keyboard.press("Tab");
    await p.keyboard.type("hello");
    check((await chat(p).locator("textarea").inputValue()) === "hello", "typing did not reach the message box");
  }],
  "a link to an Agora page opens in Agora": [DESK, {}, async (p, context) => {
    await openAt(p, GROUP);
    await shown(p);
    await chat(p).locator("#agora-link").click();
    await p.waitForURL(`${WEB}/groups`);
    check(context.pages().length === 1, "a second tab opened");
  }],
  "phone: fills the screen, back goes to Chats": [PHONE, {}, async (p) => {
    await openAt(p, DM);
    await shown(p);
    await fits(p);
    const box = await p.locator("#chat-frame").boundingBox();
    check(box.width >= 389 && box.height >= 600, `the chat is only ${box.width}x${box.height}`);
    await shot(p, "2-phone");
    await p.locator('a[aria-label*="Chats"], .topbar a[href="/chats"]').first().click();
    await p.waitForURL(`${WEB}/chats`);
  }],
  "signed out of chat: signs in by itself and keeps the conversation": [DESK, { user: 0 }, async (p) => {
    await openAt(p, GROUP);
    await shown(p);
    check((await chat(p).locator("#where").textContent()) === `#${GROUP}`, "the conversation was lost");
  }],
  "sign-in refused: says so once, no loop": [PHONE, { user: 0, signin: "refused" }, async (p) => {
    await openAt(p, GROUP);
    await p.getByText("Sign in to your chats").waitFor();
    await fits(p);
    await shot(p, "3-signin-needed");
    mode.user = ME; // signed in, in the other tab
    await p.getByRole("button", { name: "Try again here" }).click();
    await shown(p);
  }],
  "another member's chat session is replaced, never shown": [DESK, { user: 99 }, async (p) => {
    await openAt(p, GROUP);
    await shown(p);
    check(mode.user === ME, "still the other account");
  }],
  "frames refused: offers the new tab, and at once the next time": [PHONE, { frames: false }, async (p, context) => {
    await openAt(p, GROUP);
    await p.getByText("Chats could not open here").waitFor();
    await fits(p);
    await shot(p, "4-refused");
    const [tab] = await Promise.all([context.waitForEvent("page"), p.getByRole("button", { name: "Open in a new tab" }).click()]);
    await until(async () => tab.url().includes(GROUP), "the new tab opens the conversation");
    await openAt(p, DM);
    await p.getByText("Chats could not open here").waitFor({ timeout: 3000 });
  }],
};

if (SHOTS) mkdirSync(SHOTS, { recursive: true });
await new Promise((r) => server.listen(PORT, r));
const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined });
let failed = 0;
for (const [name, [device, start, run]] of Object.entries(CASES)) {
  mode = { user: ME, signin: "works", frames: true, ...start };
  const context = await browser.newContext(device);
  const p = await context.newPage();
  p.setDefaultTimeout(20000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 200)));
  try {
    await run(p, context);
    check(!errors.length, `page errors: ${errors.join(" | ")}`);
    console.log(`ok    ${name}`);
  } catch (e) {
    failed += 1;
    console.log(`FAIL  ${name}: ${String(e.message || e).split("\n")[0]} (state: ${await view(p).catch(() => "?")})`);
    await shot(p, `fail-${failed}`);
  }
  await context.close();
}
await browser.close();
server.close();
console.log(failed ? `${failed} failed` : "all passed");
process.exit(failed);
