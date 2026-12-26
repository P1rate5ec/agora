// Discovery features live walk: the hidden features in Chromium against a REAL API (dev auth, throwaway local
// database), once at phone and once at desktop width, two to four seeded members per flow. Every step asserts on
// what a member can see. After each step the screen is checked for sideways overflow, and console errors and
// failed requests are collected. The exit code is the number of failed steps.
// Env: AGORA_LIVE_WEB_URL, AGORA_LIVE_API_URL, AGORA_DATABASE_URL (database name must contain "walk": it is EMPTIED
// before each width). Optional: AGORA_DISCOVERY_PYTHON, AGORA_DISCOVERY_FLOWS (names, comma separated),
// AGORA_DISCOVERY_ONLY (single flows by title, e.g. "Cold Read"),
// AGORA_DISCOVERY_WIDTHS (phone,desktop), AGORA_DISCOVERY_THEME=dark, AGORA_DISCOVERY_TEXT=200 (percent; every
// screenshot and check then has letters of that size), AGORA_LIVE_WEB_SHOTS. Setup: web/README.md, "Discovery live walk".
import { createHarness } from "./discovery/harness.mjs";

const env = process.env;
if (!(env.AGORA_LIVE_WEB_URL && env.AGORA_LIVE_API_URL && env.AGORA_DATABASE_URL)) {
  console.log("SKIP: needs AGORA_LIVE_WEB_URL, AGORA_LIVE_API_URL and AGORA_DATABASE_URL (web/README.md)");
  process.exit(0);
}
const FLOWS = ["missing", "pilot", "desk", "reading", "help", "data", "private", "bench", "quiet", "more", "recovery"];
const FRESH = ["more", "recovery"]; // start from new members: these flows need full weekly budgets and unused vault keys
const want = (env.AGORA_DISCOVERY_FLOWS || FLOWS.join(",")).split(",");
const only = (env.AGORA_DISCOVERY_ONLY || "").split(",").filter(Boolean);
const widths = (env.AGORA_DISCOVERY_WIDTHS || "phone,desktop").split(",");

const h = await createHarness();
for (const width of widths) {
  h.reset(width);
  let first = true;
  for (const file of FLOWS.filter((f) => want.includes(f))) {
    if (FRESH.includes(file) && !first) h.reset(width);
    first = false;
    const { default: flows } = await import(`./discovery/${file}.mjs`);
    for (const [name, fn] of Object.entries(flows)) if (!only.length || only.includes(name)) await h.flow(name, () => fn(h));
  }
  await h.closeMembers();
}
process.exit(await h.report());
