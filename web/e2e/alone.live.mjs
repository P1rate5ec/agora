// Every switched-off feature on its own, the way it is released (one a week): the launch core, that one module and what
// the manifest says it `requires`, on the real API with stand-ins and one production build of the web app. Per module:
//   1. the server lists exactly these modules; navigation, All tools and search show the feature and nothing else that is off
//   2. its screens before anybody used it, and the core screens, at desktop and phone width
//   3. its main action through the screens (the feature's own live walk), then its screens again with that data in them
//   4. every background job once; no exception in the server's log
//   5. switched off again: "Not available yet", 404 from the API, no trace in the core screens
// Start it with scripts/feature_alone.sh <module>... ; web/README.md, "One feature alone". Exit code: modules with faults.
import { mkdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { appRegistry, appRoutes, closure, CORE, FLAGS, OFF } from "./alone/registry.mjs";
import { screens } from "./alone/screens.mjs";
import { API, freshDatabase, logFaults, mainAction, people, seedPeople, startApi, STATE, stopAll, WEB, workerPass } from "./alone/stack.mjs";

const env = process.env;
if (!(WEB && API && STATE && env.ALONE_PG_URL)) {
  console.log("SKIP: run scripts/feature_alone.sh");
  process.exit(0);
}
const asked = process.argv.slice(2);
const modules = !asked.length || asked[0] === "all" ? OFF : asked;
const unknown = modules.filter((m) => m !== "launch" && !OFF.includes(m));
if (unknown.length) { console.log(`not a switched-off module: ${unknown.join(", ")}\n${OFF.join(" ")}`); process.exit(100); }
const PARTS = (env.ALONE_PARTS || "empty,walk,off").split(",");

const { chromium } = createRequire(import.meta.url)("playwright");
const app = await appRegistry(STATE);
const routes = appRoutes();
const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });
process.on("SIGTERM", async () => { await stopAll(); process.exit(143); });
process.on("SIGINT", async () => { await stopAll(); process.exit(130); });

const NOT_HERE = /^(not available yet|(this )?page not found|not found|this page is not here)/i;
const CORE_SCREENS = ["/home", "/discover", "/requests", "/questions", "/chats", "/notifications", "/profile", "/settings", "/search", "/groups/explore", "/tools", "/help"];
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const fixedScreens = (mods) => [...new Set([
  ...routes.filter((r) => r.fixed && mods.includes(app.moduleForPath(r.pattern))).map((r) => r.pattern),
  ...app.FEATURES.filter((f) => mods.includes(f.module)).map((f) => `/${f.slug}`)])].filter((p) => !/\/(authorize|return|verify)$|-staff$/.test(p));

/** The feature is where a member looks for it, and no other switched-off feature is. */
async function whereItShows(s, m, on) {
  const features = await fetch(`${API}/v1/features`, { headers: { Authorization: `Bearer dev:${m.id}` } }).then((r) => r.json());
  const got = Object.keys(features.modules).sort(), want = [...CORE, ...on].sort();
  if (!same(got, want)) s.fault("GET /v1/features", `lists ${got.filter((x) => !want.includes(x)).join(", ") || "nothing extra"}; missing ${want.filter((x) => !got.includes(x)).join(", ") || "nothing"}`);
  const open = new Set(want);
  const tools = app.FEATURES.filter((f) => open.has(f.module)).map((f) => `/${f.slug}`);
  const nav = [...tools, ...app.MAIN_NAV.filter((n) => !n.staffOnly && (!n.module || open.has(n.module))).map((n) => n.href)];
  const hrefs = (sel) => m.page.locator(sel).evaluateAll((els) => [...new Set(els.map((e) => new URL(e.href).pathname))]);
  const compare = (where, have, need, all) => {
    for (const p of need) if (!have.includes(p)) s.fault(where, `${p} is missing`);
    for (const p of have) if (all && !need.includes(p) && app.moduleForPath(p) && !open.has(app.moduleForPath(p))) s.fault(where, `${p} is listed although its feature is off`);
  };
  await s.open(m, "/tools");
  compare("navigation", await hrefs(".sidebar a[href]"), nav.filter((p) => p !== "/account-status"), true);
  compare("All tools", await hrefs("#content a[href]"), tools, true);
  await m.page.setViewportSize({ width: 390, height: 844 });
  await m.page.locator(".topbar button[aria-controls=app-drawer], button[aria-controls=app-drawer]").first().click().catch(() => s.fault("phone menu", "the menu button did not open the menu"));
  await m.page.waitForTimeout(300);
  compare("phone menu", await hrefs("#app-drawer a[href]"), nav.filter((p) => app.moduleForPath(p) && on.includes(app.moduleForPath(p))), true);
  await m.page.setViewportSize({ width: 1280, height: 860 });
  const named = [...app.FEATURES.map((f) => ({ href: `/${f.slug}`, label: f.label, module: f.module })),
    ...app.MAIN_NAV.filter((n) => n.module && !n.staffOnly).map((n) => ({ href: n.href, label: n.label, module: n.module }))];
  for (const f of named.filter((x) => on.includes(x.module))) {
    await s.open(m, `/search?q=${encodeURIComponent(f.label)}`);
    const found = await hrefs("#content a[href]");
    if (!found.includes(f.href)) s.fault("search", `"${f.label}" does not find ${f.href}`);
    compare("search", found, [], true);
  }
}
const coreScreens = async (s, m, other, group) => {
  for (const p of [...CORE_SCREENS, `/profile/${other}`, ...(group ? [`/chats/${group}/manage`] : [])]) {
    m.width = "desktop";
    await s.open(m, p);
    await s.inspect(m);
  }
};

async function walkModule(module) {
  const on = module === "launch" ? [] : closure(module);
  const enabled = new Set([...CORE, ...on]);
  const faults = [], said = { module, on, screens: 0, passed: 0, skipped: [] };
  const take = (part, s) => { for (const [what, where] of s.faults) faults.push(`${part} ${where}: ${what}`); said.screens += s.seen.length; };
  const add = (part, list) => faults.push(...list.map((x) => `${part}: ${x}`));
  const visited = new Set(fixedScreens(on));

  if (PARTS.includes("empty")) {
    freshDatabase();
    await startApi(on);
    const seeded = seedPeople();
    const s = screens({ browser, app, routes, enabled, module });
    const ada = await s.member(seeded.ids.ada);
    await whereItShows(s, ada, on);
    await s.crawl(ada, fixedScreens(on));
    await coreScreens(s, ada, seeded.ids.bea, seeded.groups.alpha.id);
    await s.close();
    take("empty", s);
    add("server log", logFaults());
  }
  if (PARTS.includes("walk") && on.length) {
    const w = await mainAction(module);
    said.passed = w.passed;
    said.skipped = w.skipped;
    faults.push(...w.faults);
    add("jobs", workerPass());
    add("server log", logFaults());
    const s = screens({ browser, app, routes, enabled, module });
    const members = people();
    for (const [i, who] of members.slice(0, 3).entries()) {
      const m = await s.member(who.id);
      for (const p of await s.crawl(m, fixedScreens(on), { each: i ? 1 : 3 })) visited.add(p);
      if (!i) await coreScreens(s, m, members[1]?.id ?? who.id, who.groups[0]);
      else { await s.open(m, "/notifications"); await s.inspect(m); }
    }
    if (members.length) {
      const staff = await s.member(members.at(-1).id, "admin,moderator");
      await s.visit(staff, "/feature-queues");
    }
    await s.close();
    take("used", s);
    add("server log", logFaults());
  }
  if (PARTS.includes("off") && on.length) {
    if (!PARTS.includes("walk")) { freshDatabase(); await startApi([]); seedPeople(); }
    await startApi([]);
    const s = screens({ browser, app, routes, enabled: new Set(CORE), module: `${module}-off` });
    let members = people();
    if (!members.length) { seedPeople(); members = people(); } // its walk never got as far as making members
    const m = await s.member(members[0].id);
    m.expect = /^404 GET \/(desk|paper)\//; // a public page that is gone
    await whereItShows(s, m, []);
    for (const p of [...visited].slice(0, 14)) {
      await s.open(m, p);
      let { h1 } = await s.read(m.page);
      if (/^\/(desk|paper)\//.test(p) && !NOT_HERE.test(h1)) {  // public pages may be up to a minute old
        await m.page.waitForTimeout(62_000);
        await s.open(m, p);
        ({ h1 } = await s.read(m.page));
      }
      if (!NOT_HERE.test(h1)) s.fault(p, `switched off, but the screen says "${h1}"`);
      await s.shot(m, p);
    }
    for (const mod of on) {
      const r = await fetch(`${API}/v1/${mod}/anything`, { headers: { Authorization: `Bearer dev:${m.id}` } });
      if (r.status !== 404) s.fault(`/v1/${mod}`, `switched off, but the API answers ${r.status}`);
    }
    await coreScreens(s, m, members[1]?.id ?? m.id, members[0].groups[0]);
    await s.close();
    take("switched off", s);
    add("jobs after switching off", workerPass());
    add("server log", logFaults());
  }
  said.faults = [...new Set(faults)];
  return said;
}

const all = [];
for (const name of modules) {
  const t = Date.now();
  let r;
  try { r = await walkModule(name); } catch (e) { r = { module: name, screens: 0, passed: 0, skipped: [], faults: [`stopped: ${String(e?.message ?? e).slice(0, 600)}`] }; }
  r.seconds = Math.round((Date.now() - t) / 1000);
  all.push(r);
  mkdirSync(join(STATE, "results"), { recursive: true });
  writeFileSync(join(STATE, "results", `${name}.json`), JSON.stringify(r, null, 1));
  const flags = closure(name).flatMap((m) => FLAGS[m] ?? []).map((f) => `AGORA_FLAG_${f}=1`);
  console.log(`\n${r.faults.length ? "FAIL" : "PASS"} ${name} (${r.screens} screens, ${r.passed} steps of its walk, ${r.seconds} s)${flags.length ? `; also needs ${flags.join(" ")}` : ""}`);
  for (const x of r.skipped) console.log(`   skipped: ${x}`);
  for (const f of r.faults) console.log(`   - ${f}`);
}
await browser.close();
await stopAll();
const bad = all.filter((r) => r.faults.length);
if (all.length > 1) console.log(`\n${all.length - bad.length}/${all.length} modules work alone${bad.length ? `; not: ${bad.map((r) => r.module).join(", ")}` : ""}`);
process.exit(Math.min(bad.length, 99));
