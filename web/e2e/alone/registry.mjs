// What web/e2e/alone.live.mjs walks: the app's own feature registry (src/lib), the release manifest, and for each
// switched-off module the live walk that does its main action, with the extra settings it needs.
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const WEB_DIR = join(ROOT, "web");
export const MANIFEST = JSON.parse(readFileSync(join(ROOT, "services/agora/release_manifest.json"), "utf8")).modules;
export const CORE = Object.keys(MANIFEST).filter((m) => MANIFEST[m].channel === "core");

/** A module and everything the manifest says it needs. */
export function closure(module) {
  const out = new Set();
  const add = (m) => { if (!out.has(m)) { out.add(m); (MANIFEST[m]?.requires ?? []).forEach(add); } };
  add(module);
  return [...out];
}

/** Second switches: these stay shut after the manifest opens the module, until the variable is set too. */
export const FLAGS = {
  lookthenpay: ["LOOKTHENPAY"], ideamarket: ["IDEAMARKET"], ipregistry: ["IP_TITLES"], cleantitle: ["CLEANTITLE"], folklore: ["FOLKLORE"],
  grantshelf: ["GRANTSHELF"], labrefs: ["LABREFS"], rulebooks: ["RULEBOOKS"], humanhand: ["HUMANHAND"], ifwevanish: ["IFWEVANISH"],
  coopmodel: ["COOPMODEL"], blindvalidation: ["BLINDVALIDATION"], publishing: ["JOURNALS"], outsidetesters: ["OUTSIDE_TESTERS"],
  settleit: ["SETTLEIT_PUBLISH"], workspaces: ["OWN_SERVER"],
};

const discovery = (...flows) => ({ kind: "discovery", flows });
const hidden = (name) => ({ kind: "hidden", name });
const collab = (...files) => ({ kind: "collab", files });
const ai = (steps) => ({ kind: "ai", steps });
/** The main action, done on the screens by the live walk that already exists for the feature. */
export const WALKS = {
  missingpiece: discovery("Missing Piece", "Opportunities", "Replicate This"), frontdesk: discovery("Front Desk"),
  paperrooms: discovery("Paper Rooms"), seal: hidden("seal"), vault: discovery("Idea Vault"), secondopinion: discovery("Second Opinion"),
  coldread: discovery("Cold Read"), assists: collab("assists"), surveys: hidden("surveys"), tally: collab("tally"),
  folklore: { kind: "story", only: "folklore" }, datafinder: discovery("Who Has This Data"),
  pilotmatch: discovery("Pilot Match"), raceradar: discovery("Race Radar"), nearmiss: discovery("Near-Miss Exchange"),
  labrefs: discovery("Two-Way References"), grantshelf: discovery("Grant Shelf"),
  anomaly: discovery("Anomaly Drawer"), handover: discovery("Unfinished Business"), outsideear: discovery("Outside Ear"),
  overmyshoulder: discovery("Over My Shoulder"), securemsg: discovery("Secure messages"), humanhand: discovery("Human Hand Record"),
  ftlabs: discovery("Fine-tuning labs"),
  rosetta: { kind: "story", only: "rosetta" }, makingof: { kind: "story", only: "makingof" },
  favorloops: collab("favor-loops"), manyhands: collab("many-hands"), proam: collab("pro-am"), rulebooks: collab("rulebooks"),
  passport: collab("agent-passport"), coopmodel: collab("co-op-model"), ifwevanish: collab("if-we-vanish"),
  neutralground: collab("neutral-ground"), workspaces: collab("workspaces", "workspaces-own"),
  business: hidden("business"), cleantitle: hidden("cleantitle"), escrow: hidden("escrow"), ideamarket: hidden("ideamarket"),
  ipregistry: hidden("ipregistry"), ledger: hidden("ledger"), lookthenpay: hidden("lookthenpay"), payments: hidden("payments"),
  settleit: hidden("settleit"), tickles: hidden("tickles"),
  houseexam: { kind: "models", only: "exam" }, fieldverdict: { kind: "models", only: "verdict" },
  referee: { kind: "ground", only: "referee" }, score: { kind: "ground", only: "score" }, travelinganalysis: { kind: "ground", only: "traveling" },
  blindvalidation: { kind: "trust", only: "bv" }, outsidetesters: { kind: "trust", only: "ot" }, publishing: { kind: "pub" },
  agents: ai("^(setup|my-ai|brief|draft|prescreen|study room|group assistant)"), bots: ai("^(setup|bot)"),
  byoagent: ai("^(setup|outside AI)"), signedskills: ai("^(setup|signed skill)"),
};
/** Likely first releases first, then every other switched-off module. */
const FIRST = ["missingpiece", "frontdesk", "paperrooms", "seal", "vault", "secondopinion", "coldread", "assists", "surveys", "tally", "folklore", "datafinder"];
export const OFF = [...FIRST, ...Object.keys(MANIFEST).filter((m) => MANIFEST[m].channel === "off" && !FIRST.includes(m)).sort()];

/** The app's navigation and feature registry, bundled from TypeScript (rolldown comes with the test runner). */
export async function appRegistry(stateDir) {
  const { rolldown } = await import(pathToFileURL(join(WEB_DIR, "node_modules/rolldown/dist/index.mjs")).href);
  mkdirSync(stateDir, { recursive: true });
  const entry = join(stateDir, "registry-entry.ts");
  const src = (f) => JSON.stringify(join(WEB_DIR, "src/lib", f));
  writeFileSync(entry, `export { FEATURES } from ${src("features.ts")};\nexport { MAIN_NAV } from ${src("nav.ts")};\nexport { moduleForPath } from ${src("release.ts")};\n`);
  const bundle = await rolldown({ input: entry, platform: "node" });
  const file = join(stateDir, "registry.mjs");
  await bundle.write({ file, format: "esm" });
  await bundle.close();
  return import(`${pathToFileURL(file).href}?t=${Date.now()}`);
}

/** Every page of the app: {pattern: "/seals/[id]", re, fixed}. */
export function appRoutes() {
  const base = join(WEB_DIR, "src/app");
  const out = [];
  const walk = (dir) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (e.isDirectory()) walk(join(dir, e.name));
      else if (/^(page\.tsx|route\.ts)$/.test(e.name)) {
        const pattern = `/${relative(base, dir)}`.replace(/\/\([^)]+\)/g, "").replace(/\/$/, "") || "/";
        if (pattern === "/[feature]") continue;
        out.push({ pattern, fixed: !pattern.includes("["), re: new RegExp(`^${pattern.replace(/\[[^\]]+\]/g, "[^/]+")}/?$`) });
      }
    }
  };
  walk(base);
  return out.sort((a, b) => Number(b.fixed) - Number(a.fixed));
}
