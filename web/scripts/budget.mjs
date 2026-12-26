// Speed budget: after `next build`, the JavaScript and CSS each core route downloads on a cold visit (gzip, as the
// web server sends it) must stay within budget, and a real build must carry no mock data. Run: npm run budget.
// A new tool should not move these numbers: load it on its own route, or with import() when it is opened. Raise a
// budget only when the screen itself grew on purpose.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { gzipSync } from "node:zlib";

const root = path.resolve(import.meta.dirname, "..");
const next = path.join(root, ".next");
/** KB of gzip per route: [JavaScript, CSS]. */
export const BUDGETS = {
  "/": [233, 27], "/signin": [228, 27], "/waitlist/confirm": [227, 27], "/home": [272, 35], "/discover": [262, 33],
  "/requests": [257, 33], "/chats": [269, 32], "/questions": [265, 31], "/notifications": [257, 32],
  "/profile": [272, 35], "/settings": [252, 30],
};
// Text that only the mock API's fixtures contain.
const MOCK_MARKS = ["Northwind", "u_lin", "mockState"];

const sizes = new Map();
function gz(file) {
  if (!sizes.has(file)) sizes.set(file, gzipSync(readFileSync(path.join(next, file.replace(/^\.next\//, "")))).length);
  return sizes.get(file);
}

/** The stylesheets a route's layouts and page ask for (Next's client reference manifest of that page). */
function cssFiles(appPath) {
  const file = path.join(next, "server", "app", `${appPath}_client-reference-manifest.js`);
  const box = { globalThis: {} };
  box.globalThis = box;
  vm.runInNewContext(readFileSync(file, "utf8"), box);
  const manifest = Object.values(box.__RSC_MANIFEST)[0];
  const keys = Object.entries(manifest.entryCSSFiles).filter(([k]) => !/\/(error|not-found|global-error)$/.test(k));
  return [...new Set(keys.flatMap(([, list]) => list.map((c) => c.path)))];
}

const stats = JSON.parse(readFileSync(path.join(next, "diagnostics", "route-bundle-stats.json"), "utf8"));
const appPaths = Object.keys(JSON.parse(readFileSync(path.join(next, "server", "app-paths-manifest.json"), "utf8")));
const failures = [];
const firstLoad = new Set();
console.log("route               js KB (budget)    css KB (budget)");
for (const [route, [jsMax, cssMax]] of Object.entries(BUDGETS)) {
  const row = stats.find((r) => r.route === route);
  const appPath = appPaths.find((p) => p.endsWith("/page") && p.replace(/\/\([^)]+\)/g, "").replace(/\/page$/, "") === route.replace(/\/$/, ""));
  if (!row || !appPath) { failures.push(`${route}: not in the build (renamed? update BUDGETS)`); continue; }
  row.firstLoadChunkPaths.forEach((f) => firstLoad.add(f));
  const js = row.firstLoadChunkPaths.reduce((n, f) => n + gz(f), 0) / 1024;
  const css = cssFiles(appPath).reduce((n, f) => n + gz(f), 0) / 1024;
  console.log(`${route.padEnd(19)} ${js.toFixed(1).padStart(6)} (${jsMax})      ${css.toFixed(1).padStart(6)} (${cssMax})`);
  if (js > jsMax) failures.push(`${route}: ${js.toFixed(1)} KB of JavaScript, budget ${jsMax}`);
  if (css > cssMax) failures.push(`${route}: ${css.toFixed(1)} KB of CSS, budget ${cssMax}`);
}

if (!["1", "true"].includes(process.env.NEXT_PUBLIC_API_MOCK ?? "")) {
  const dir = path.join(next, "static", "chunks");
  if (existsSync(dir)) {
    for (const name of readdirSync(dir, { recursive: true }).filter((n) => n.endsWith(".js"))) {
      const text = readFileSync(path.join(dir, name), "utf8");
      const found = MOCK_MARKS.filter((m) => text.includes(m));
      if (found.length) failures.push(`mock data in a production build: ${name} contains ${found.join(", ")}`);
    }
  }
}

if (failures.length) {
  console.error(`\n${failures.join("\n")}`);
  process.exit(1);
}
