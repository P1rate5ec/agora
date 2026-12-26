// Speed walk: a mid-range phone (390 px, CPU slowed 4x, slow 4G) against a running web app and API. Not part of CI.
// For each core route, a cold load: bytes over the wire by kind, API calls (repeats listed), LCP, CLS, long-task time,
// and what the largest paint was. Then one tap, timed to the next paint (an INP stand-in).
//   AGORA_PERF_WEB_URL (default http://localhost:3000), AGORA_PERF_USER (dev-auth user id, default u_ada),
//   AGORA_PERF_THROTTLE=0 (bytes only, fast), AGORA_PERF_ROUTES (comma list), AGORA_PERF_OUT (JSON file),
//   AGORA_SMOKE_CHROMIUM (optional browser). The API must allow dev auth (test servers only).
import { createRequire } from "node:module";
import { writeFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const WEB = (process.env.AGORA_PERF_WEB_URL || "http://localhost:3000").replace(/\/$/, "");
const USER = process.env.AGORA_PERF_USER || "u_ada";
const THROTTLE = process.env.AGORA_PERF_THROTTLE !== "0";
const ROUTES = (process.env.AGORA_PERF_ROUTES
  || "/,/signin,/home,/discover,/requests,/chats,/questions,/notifications,/profile,/settings").split(",");
const SIGNED_OUT = new Set(["/", "/signin"]);

const OBSERVE = `
  window.__perf = { lcp: 0, lcpEl: "", cls: 0, long: 0, shifts: [] };
  const name = (n) => n ? (n.nodeName + "." + String(n.className || "").slice(0, 40)) : "";
  new PerformanceObserver((l) => { for (const e of l.getEntries()) { window.__perf.lcp = e.startTime; window.__perf.lcpEl = name(e.element); } })
    .observe({ type: "largest-contentful-paint", buffered: true });
  new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) {
    window.__perf.cls += e.value; window.__perf.shifts.push([Math.round(e.startTime), +e.value.toFixed(3), name(e.sources?.[0]?.node)]); } })
    .observe({ type: "layout-shift", buffered: true });
  new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__perf.long += Math.max(0, e.duration - 50); })
    .observe({ type: "longtask", buffered: true });
`;

async function measure(browser, route) {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  if (!SIGNED_OUT.has(route)) {
    const session = JSON.stringify({ accessToken: `dev:${USER}`, kind: "dev", userId: USER });
    await context.addInitScript((s) => window.sessionStorage.setItem("agora.session", s), session);
  }
  await context.addInitScript(OBSERVE);
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("Network.enable");
  if (THROTTLE) {
    await cdp.send("Network.emulateNetworkConditions",
      { offline: false, latency: 150, downloadThroughput: 200_000, uploadThroughput: 93_750 });
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  }
  const seen = new Map();
  const bytes = { js: 0, css: 0, font: 0, image: 0, html: 0, api: 0, other: 0 };
  const api = [];
  const files = [];
  cdp.on("Network.requestWillBeSent", (e) => seen.set(e.requestId, { url: e.request.url, type: e.type, method: e.request.method }));
  cdp.on("Network.loadingFinished", (e) => {
    const r = seen.get(e.requestId);
    if (!r) return;
    const url = new URL(r.url);
    let kind = { Script: "js", Stylesheet: "css", Font: "font", Image: "image", Document: "html", Fetch: "api", XHR: "api" }[r.type] || "other";
    if (kind === "api" && !url.pathname.startsWith("/v1/")) kind = "other";
    bytes[kind] += e.encodedDataLength;
    if (kind === "api" && r.method !== "OPTIONS") api.push(url.pathname.replace("/v1", "") + url.search);
    if (kind === "js" || kind === "css" || kind === "font") files.push([url.pathname.split("/").pop(), Math.round(e.encodedDataLength)]);
  });
  const t0 = Date.now();
  await page.goto(WEB + route, { waitUntil: "load" });
  await page.waitForLoadState("networkidle").catch(() => {});
  const settled = Date.now() - t0;
  await page.waitForTimeout(300);
  const perf = await page.evaluate(() => window.__perf);
  // Tap to next paint: open the phone menu (or press the first button) and time until two frames later.
  const tap = await page.evaluate(async () => {
    const el = document.querySelector("header button, main button, button");
    if (!el) return null;
    const start = performance.now();
    el.click();
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    return Math.round(performance.now() - start);
  });
  await context.close();
  const kb = Object.fromEntries(Object.entries(bytes).map(([k, v]) => [k, +(v / 1024).toFixed(1)]));
  const counts = {};
  for (const a of api) counts[a] = (counts[a] || 0) + 1;
  return { route, kb, lcp: Math.round(perf.lcp), lcpEl: perf.lcpEl, cls: +perf.cls.toFixed(3), tbt: Math.round(perf.long), tap,
    settled, apiCalls: api.length, repeats: Object.entries(counts).filter(([, n]) => n > 1), api, shifts: perf.shifts, files };
}

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--no-sandbox"] });
const out = [];
for (const route of ROUTES) {
  const r = await measure(browser, route);
  out.push(r);
  console.log(`${route.padEnd(15)} js ${r.kb.js} css ${r.kb.css} font ${r.kb.font} img ${r.kb.image} KB | LCP ${r.lcp} CLS ${r.cls} `
    + `TBT ${r.tbt} tap ${r.tap} settled ${r.settled} | api ${r.apiCalls}${r.repeats.length ? " repeats " + JSON.stringify(r.repeats) : ""}`);
}
await browser.close();
if (process.env.AGORA_PERF_OUT) writeFileSync(process.env.AGORA_PERF_OUT, JSON.stringify(out, null, 1));
