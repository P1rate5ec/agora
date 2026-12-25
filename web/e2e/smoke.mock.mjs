// Browser smoke walk of the web app in MOCK mode (NEXT_PUBLIC_API_MOCK=1: in-memory fixtures, no API, no engines), so
// it can run on every CI run and locally without the live harness (scripts/ci_local.sh e2e-mock). It opens each main
// screen in Chromium and fails a screen on: an HTTP status >= 500, an uncaught page error, the Next.js error overlay
// text, or an empty <body>. It proves the screens build and render, nothing about the real API (the *.live.mjs walks do
// that against the live-local harness, nightly). Exit code = number of failed screens.
//   AGORA_SMOKE_WEB_URL (default http://localhost:3000), AGORA_SMOKE_SHOTS (optional screenshot folder),
//   AGORA_SMOKE_CHROMIUM (optional: an installed Chrome/Chromium instead of Playwright's own download)
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { STAFF_ROUTES, staffOn } from "./staff-mock.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_SMOKE_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const SHOTS = process.env.AGORA_SMOKE_SHOTS || "";
const ROUTES = [
  "/", "/signin", "/terms", "/privacy", "/help", "/rules", "/contact", "/status",
  "/home", "/discover", "/requests", "/chats", "/profile", "/notifications", "/settings", "/search",
  "/questions", "/questions/q_bloom", "/questions/ask", "/questions?c=replication", "/questions/q_anon",
  "/questions/communities/new", "/questions/communities/replication", "/questions/review",
  "/chats/g_bayes", "/chats/g_bayes/manage", "/account-status", "/moderation", "/support-queue", "/waitlist-staff", "/operations", "/escrow-staff", "/feature-queues", "/invite", "/no-such-page",
  "/surveys", "/secure", "/reputation", "/profile/avatar", "/profile/u_lin", "/tools", "/connect-ai", "/idea-market", "/look-then-pay", "/escrow", "/business",
  ...STAFF_ROUTES, // last: they switch features and the admin role on (see staff-mock.mjs)
];
const BROKEN = /Application error|Unhandled Runtime Error|Internal Server Error/;

if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const executablePath = process.env.AGORA_SMOKE_CHROMIUM || undefined;
const browser = await chromium.launch({ executablePath, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
const context = await browser.newContext();
let failed = 0;
for (const route of ROUTES) {
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 200)));
  try {
    if (STAFF_ROUTES.includes(route)) await staffOn(page);
    const res = await page.goto(`${WEB}${route}`, { waitUntil: "networkidle", timeout: 45000 });
    const status = res ? res.status() : 0;
    const text = (await page.locator("body").innerText({ timeout: 10000 })).trim();
    if (status >= 500) errors.push(`HTTP ${status}`);
    if (BROKEN.test(text)) errors.push(`error text: ${text.match(BROKEN)[0]}`);
    if (!text) errors.push("empty body");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/${route === "/" ? "root" : route.slice(1).replace(/[^A-Za-z0-9._-]/g, "_")}.png` });
  } catch (e) {
    errors.push(String(e.message || e).split("\n")[0]);
  }
  if (errors.length) {
    failed += 1;
    console.log(`FAIL ${route}: ${errors.join("; ")}`);
  } else {
    console.log(`PASS ${route}`);
  }
  await page.close();
}
await browser.close();
console.log(`${ROUTES.length - failed}/${ROUTES.length} screens rendered`);
process.exit(failed);
