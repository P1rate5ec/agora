// Accessibility walk of EVERY screen in MOCK mode with every feature switched on (NEXT_PUBLIC_API_MOCK=1).
// Full local audit:  AGORA_A11Y_FULL=1 AGORA_SMOKE_WEB_URL=http://localhost:3000 node e2e/a11y.mock.mjs
// CI (quick, default): each route once; see e2e/a11y-routes.mjs for the list.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { ROUTES } from "./a11y-routes.mjs";
import { allOn, audit, WEB } from "./a11y-lib.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const FULL = !!process.env.AGORA_A11Y_FULL;
const WIDTHS = (process.env.AGORA_A11Y_WIDTHS || (FULL ? "320,768,1280" : "320,1280")).split(",").map(Number);
const routes = process.env.AGORA_A11Y_ROUTES ? process.env.AGORA_A11Y_ROUTES.split(",") : ROUTES;

const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--disable-dev-shm-usage", "--no-sandbox"] });
const found = new Set();
const titles = {};
let failed = 0;
for (const width of WIDTHS) {
  const context = await browser.newContext({ bypassCSP: true, viewport: { width, height: 860 }, reducedMotion: "reduce", hasTouch: width <= 860, isMobile: width <= 860 });
  await allOn(context);
  const page = await context.newPage();
  for (const route of routes) {
    // CI: full rules on phone; desktop re-checks the same screen in the other two themes.
    const themes = FULL ? ["dark", "light", "sumi"] : width <= 400 ? ["dark"] : ["light", "sumi"];
    const r = await audit(page, route, width, themes);
    for (const h of r.links) found.add(h);
    titles[route] = r.title;
    if (r.problems.length) { failed += 1; console.log(`FAIL ${width} ${route}:\n  - ${r.problems.slice(0, 14).join("\n  - ")}`); }
    else if (FULL) console.log(`PASS ${width} ${route}`);
  }
  await context.close();
}
await browser.close();
if (process.env.AGORA_A11Y_OUT) writeFileSync(process.env.AGORA_A11Y_OUT, JSON.stringify({ found: [...found].sort(), titles }, null, 1));
console.log(failed ? `${failed} failed` : `a11y: ${routes.length} routes passed at ${WIDTHS.join(", ")}`);
process.exit(failed ? 1 : 0);
