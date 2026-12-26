// Shared parts of web/e2e/launch.live.mjs: people who sign up at the (stand-in) sign-in server like anyone would, calls
// as one of them, and the stand-ins' control routes. The steps, and the checks every step gets for free (page errors,
// console errors, unexpected 4xx/5xx answers, failed requests), come from ./../hidden/lib.mjs.
import { API, WEB, check, member, open as openPage, settle, shot } from "../hidden/lib.mjs";

export * from "../hidden/lib.mjs";
export const ENGINE = process.env.AGORA_LIVE_ENGINE_URL;
export const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
export const PASSWORD = "walk-only-1";

/** The stand-ins' control routes (server.py). */
export async function walk(path, body) {
  const r = await fetch(`${ENGINE}/walk/${path}`, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  check(r.ok, `walk/${path} answered ${r.status}`);
  return r.json();
}
export async function job(name) {
  const { status } = await walk("job", { name });
  check(status === "ok", `job ${name}: ${status}`);
}
export const sql = (statement) => walk("sql", { statement });
/** The newest e-mail to an address, sent by the jobs of the worker. */
export async function mailTo(to, subject) {
  const all = (await walk(`mail?to=${encodeURIComponent(to)}`)).filter((m) => !subject || subject.test(m.subject));
  check(all.length, `no e-mail ${subject ?? ""} to ${to}`);
  return all.at(-1);
}

export async function person(browser, key, name, options = {}) {
  const m = await member(browser, key, name, "", options);
  m.email = `${key}@walk.example`;
  m.phone = !!options.isMobile;
  return m;
}

/** On a machine short of memory the browser can lose a page. That says nothing about Agora: the member opens a new one
 * and is signed in again by the sign-in server, and the step goes on. */
async function newPage(m) {
  await m.page.close().catch(() => {});
  m.page = await m.context.newPage();
  m.page.setDefaultTimeout(15000);
  await m.page.goto(`${WEB}/signin`);
  await m.page.getByRole("button", { name: /^Sign in/ }).first().click();
  await m.page.waitForURL((u) => u.href.startsWith(WEB) && !/^\/(signin|auth)/.test(u.pathname));
  await settle(m);
}
export async function open(m, path) {
  try {
    await openPage(m, path);
  } catch (e) {
    if (!/crash/i.test(e.message)) throw e;
    console.log(`NOTE  ${m.key}'s page was lost by the browser; opened again`);
    await newPage(m);
    await openPage(m, path);
  }
}
const session = (m, page = m.page) => page.evaluate(() => JSON.parse(window.sessionStorage.getItem("agora.session") ?? "null"));
/** A call as this member, with the token their browser holds now. */
export async function as(m, method, path, body) {
  const s = (await session(m).catch(() => null)) ?? m.last;
  if (s?.accessToken) m.last = s;
  const r = await fetch(`${API}/v1${path}`, { method, headers: { Authorization: `Bearer ${m.last?.accessToken}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await r.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* not JSON */ }
  return { status: r.status, body: json, text };
}
export async function must(m, method, path, body) {
  const r = await as(m, method, path, body);
  check(r.status < 300, `${m.key} ${method} ${path}: ${r.status} ${r.text.slice(0, 300)}`);
  return r.body;
}

/** The sign-in server's own page: make the account the first time, then sign in. */
export async function atSignIn(m, how = "signin", page = m.page) {
  await page.waitForURL((u) => u.href.startsWith(ENGINE));
  await page.locator("#email").fill(m.email);
  await page.locator("#password").fill(PASSWORD);
  if (how === "register") await page.locator("#name").fill(m.name);
  await page.locator(`button[value=${how}]`).click();
  await page.waitForURL((u) => u.href.startsWith(WEB) && u.pathname !== "/auth/callback");
}

export async function toast(m, what) {
  await m.page.locator(".kit-toast, [role=status], [role=alert]").filter({ hasText: what }).first().waitFor()
    .catch(() => { throw new Error(`${m.key} gets no message ${what}`); });
}
export const at = (m) => new URL(m.page.url()).pathname;
export { settle, shot };
