// The moving parts of web/e2e/alone.live.mjs: a fresh database per phase, the API with exactly one feature switched on
// (it alone is restarted; the web app keeps running), one worker pass, and the feature's own live walk.
import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync, openSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { closure, FLAGS, MANIFEST, ROOT, WALKS } from "./registry.mjs";

const env = process.env;
export const WEB = env.ALONE_WEB_URL, API = env.ALONE_API_URL, STATE = env.ALONE_STATE, PG = env.ALONE_PG_URL;
const PY = env.ALONE_PY, PORT = Number(env.ALONE_API_PORT), DB = env.ALONE_DB, TEMPLATE = env.ALONE_TEMPLATE;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const running = new Set();
let api = null;

const dbTool = (...args) => execFileSync(PY, [join(ROOT, "scripts/alone_db.py"), ...args], { encoding: "utf8", env: { ...env, ...current }, stdio: ["ignore", "pipe", "pipe"] });
export const freshDatabase = () => dbTool("clone", PG, TEMPLATE, DB);
export const people = () => JSON.parse(dbTool("people").trim().split("\n").pop());

/** The settings a server gets when exactly these modules are open. `on` = [] is the launch as it is. */
export function settings(on) {
  const money = on.some((m) => MANIFEST[m].money);
  const work = join(STATE, "work");
  return {
    PYTHONPATH: join(ROOT, "services"), AGORA_ENV: "dev", AGORA_ROLE: "api", AGORA_DEV_AUTH: "1", AGORA_DATABASE_URL: `${PG}/${DB}`,
    AGORA_PUBLIC_BASE_URL: API, AGORA_WEB_URL: WEB, AGORA_CORS_ORIGINS: WEB,
    AGORA_FEATURES_ENABLED: on.length ? on.join(",") : "launch", ...(money ? { AGORA_PAYMENTS_ACTIVATED: "1" } : {}),
    ...Object.fromEntries(on.flatMap((m) => (FLAGS[m] ?? []).map((f) => [`AGORA_FLAG_${f}`, "1"]))),
    AGORA_ANON_RATE_LIMIT_PER_MINUTE: "0", AGORA_IP_RATE_LIMIT_PER_MINUTE: "0", AGORA_USER_RATE_LIMIT_PER_MINUTE: "0",
    AGORA_RATE_CLASS_AI_PER_MINUTE: "600", AGORA_SEAL_SANDBOX_TIMESTAMP: "1", AGORA_FIELDVERDICT_MIN_VOTERS: "3", AGORA_FIELDVERDICT_MIN_VOTES: "2",
    AGORA_LTP_HELD_DIR: join(work, "held"), AGORA_NEUTRALGROUND_WORK_DIR: join(work, "ground"), AGORA_TA_PACKAGE_DIR: join(work, "packages"),
    AGORA_TA_DATA_DIR: join(work, "data"), AGORA_KEY_DIR: join(work, "keys"),
    ...(env.ALONE_CONTAINERS === "1" ? { AGORA_NEUTRALGROUND_PROVIDER: "container", AGORA_LTP_GROUND: "sealed" } : { AGORA_LTP_GROUND: "fake" }),
  };
}
let current = settings([]);

function start(name, args, extra = {}) {
  const log = join(STATE, `${name}.log`);
  const out = openSync(log, "a");
  const p = spawn(PY, args, { cwd: join(ROOT, "services"), env: { ...env, ...current, ...extra }, stdio: ["ignore", out, out] });
  p.log = log;
  running.add(p);
  p.on("exit", () => { p.gone = true; running.delete(p); });
  return p;
}
async function stop(p) {
  if (!p || p.gone) return;
  p.kill("SIGTERM");
  for (let i = 0; i < 40 && !p.gone; i += 1) await sleep(100);
  if (!p.gone) p.kill("SIGKILL");
  for (let i = 0; i < 40 && !p.gone; i += 1) await sleep(50);
}
export async function stopAll() {
  await Promise.all([...running].map(stop));
}

const SERVERS = {
  story: () => [join(ROOT, "web/e2e/story-live-server.py"), "--port", String(PORT)],
  models: () => [join(ROOT, "web/e2e/models.live.helper.py"), "serve", String(PORT)],
  ai: () => [join(ROOT, "scripts/hidden_ai_server.py")],
};
/** Restart the API with these modules open (plus the launch core). */
export async function startApi(on, server = "") {
  await stop(api);
  current = settings(on);
  rmSync(join(STATE, "api.log"), { force: true });
  mkdirSync(join(STATE, "work/keys"), { recursive: true, mode: 0o700 });
  const args = SERVERS[server]?.() ?? [join(ROOT, "scripts/discovery_api.py"), String(PORT)];
  api = start("api", args, { AGORA_WALK_API_PORT: String(PORT), AGORA_WALK_RECEIVER: `http://127.0.0.1:${PORT + 1}` });
  for (let i = 0; i < 240; i += 1) {
    if (api.gone) break;
    if (await fetch(`${API}/healthz`).then((r) => r.ok, () => false)) return;
    await sleep(500);
  }
  throw new Error(`the API did not start: ${tail(join(STATE, "api.log"))}`);
}
const tail = (file, n = 8) => (existsSync(file) ? readFileSync(file, "utf8").trim().split("\n").slice(-n).join(" | ") : "");

/** Errors a server wrote to its log: an exception somewhere no screen shows (an event handler, a job). */
export function logFaults(file = "api.log") {
  const path = join(STATE, file);
  if (!existsSync(path)) return [];
  const lines = readFileSync(path, "utf8").split("\n");
  const out = new Set();
  lines.forEach((l, i) => {
    if (/Traceback \(most recent call last\)/.test(l)) {
      const end = lines.slice(i + 1).find((x) => /^[A-Za-z_][\w.]*(Error|Exception|Unavailable|Warning|Refused|Timeout)?\b.*:/.test(x) && !x.startsWith(" "));
      out.add(`${file}: ${(end ?? l).slice(0, 220)}`);
    } else if (/^(ERROR|CRITICAL)\b|"level": ?"(ERROR|CRITICAL)"/i.test(l) && !/Exception in ASGI/.test(l)) out.add(`${file}: ${l.slice(0, 220)}`);
  });
  return [...out];
}

const node = (script, extra, seconds) => new Promise((done) => {
  const lines = [];
  const p = spawn(process.execPath, [join(ROOT, "web/e2e", script)], { cwd: ROOT, env: { ...env, ...current, ...extra }, stdio: ["ignore", "pipe", "pipe"] });
  running.add(p);
  const timer = setTimeout(() => { lines.push(`FAIL ${script}: stopped after ${seconds} seconds`); p.kill("SIGKILL"); }, seconds * 1000);
  let rest = "";
  const read = (b) => { rest += b; const parts = rest.split("\n"); rest = parts.pop(); lines.push(...parts); };
  p.stdout.on("data", read);
  p.stderr.on("data", read);
  p.on("exit", (code) => { clearTimeout(timer); running.delete(p); p.gone = true; if (rest) lines.push(rest); done({ code: code ?? 1, lines }); });
});

/** The feature's own walk on a fresh database, with nothing else open. Returns {passed, skipped, faults}. */
export async function mainAction(module) {
  const w = WALKS[module];
  if (!w) return { passed: 0, skipped: [], faults: [`no live walk is named for ${module} (web/e2e/alone/registry.mjs)`] };
  const on = closure(module);
  freshDatabase();
  await startApi(on, w.kind);
  const shots = join(STATE, "shots", module, "walk");
  mkdirSync(shots, { recursive: true });
  const live = { AGORA_LIVE_WEB_URL: WEB, AGORA_LIVE_API_URL: API, AGORA_LIVE_WEB_SHOTS: shots, AGORA_LIVE_SHOTS: shots, AGORA_ALONE: "1" };
  const helpers = [];
  const results = [];
  const run = async (script, extra = {}, seconds = 1500) => results.push(await node(script, { ...live, ...extra }, seconds));
  if (w.kind === "discovery") {
    await run("discovery.live.mjs", { AGORA_DISCOVERY_ONLY: w.flows.join(","), AGORA_DISCOVERY_WIDTHS: env.ALONE_WALK_WIDTH || "desktop", AGORA_DISCOVERY_PYTHON: PY });
  } else if (w.kind === "hidden") {
    helpers.push(start("worker", ["-m", "agora.worker", "--poll", "5"]));
    await run("hidden-features.live.mjs", { LIVE_HIDDEN_ONLY: w.name, LIVE_HIDDEN_PY: PY, LIVE_HIDDEN_HELPER: join(ROOT, "scripts/live_hidden_helper.py") });
  } else if (w.kind === "collab") {
    execFileSync(PY, [join(ROOT, "web/e2e/collab_seed.py")], { env: { ...env, ...current }, cwd: join(ROOT, "services"), stdio: "pipe" });
    people(); // onboarding is behind them
    for (const f of w.files) await run(`collab/${f}.live.mjs`, { AGORA_LIVE_PYTHON: PY, AGORA_LIVE_KEYS: join(shots, `keys-${Date.now()}`) });
  } else if (w.kind === "story") await run("story.live.mjs", { AGORA_STORY_ONLY: w.only });
  else if (w.kind === "models") {
    helpers.push(start("models", [join(ROOT, "web/e2e/models.live.helper.py"), "models", String(PORT + 2)]));
    await sleep(3000);
    await run("models.live.mjs", { AGORA_LIVE_MODEL_URL: `http://127.0.0.1:${PORT + 2}`, AGORA_LIVE_PY: PY, WALK_ONLY: w.only });
  } else if (w.kind === "ground") await run("ground.live.mjs", { GROUND_WEB_URL: WEB, GROUND_API_URL: API, GROUND_PY: PY, GROUND_ONLY: w.only, GROUND_SHOTS: shots });
  else if (w.kind === "trust") await run("trust.live.mjs", { TRUST_LIVE: "1", TRUST_LIVE_WEB: WEB, TRUST_LIVE_API: API, TRUST_LIVE_PY: PY, TRUST_LIVE_SHOTS: shots, TRUST_LIVE_ONLY: w.only });
  else if (w.kind === "pub") await run("pub.live.mjs", { PUB_LIVE: "1", PUB_LIVE_WEB: WEB, PUB_LIVE_API: API, PUB_LIVE_PY: PY, PUB_LIVE_SHOTS: shots });
  else if (w.kind === "ai") await run("hidden-ai.local.mjs", { AGORA_WALK_WEB: WEB, AGORA_WALK_API: API, AGORA_WALK_RECEIVER_PORT: String(PORT + 1), AGORA_WALK_SHOTS: shots, AGORA_WALK_ONLY: w.steps });
  for (const h of helpers) await stop(h);
  const lines = results.flatMap((r) => r.lines);
  writeFileSync(join(STATE, `${module}.walk.log`), lines.join("\n"));
  const passed = lines.filter((l) => /^PASS\b/.test(l)).length;
  const faults = lines.filter((l) => /^FAIL\b/.test(l)).map((l) => `walk: ${l.slice(5, 420)}`);
  if (!faults.length && results.some((r) => r.code)) faults.push(`walk: ended with code ${results.map((r) => r.code)}: ${lines.slice(-4).join(" | ").slice(0, 300)}`);
  if (!passed && !faults.length) faults.push(`walk: did nothing: ${lines.slice(-2).join(" | ").slice(0, 300)}`);
  return { passed, skipped: lines.filter((l) => /^\s*SKIP\b/.test(l)).map((l) => l.trim().slice(0, 200)), faults };
}

/** Every periodic job that runs with this feature on, once, as the worker runs them. */
export function workerPass() {
  rmSync(join(STATE, "worker-once.log"), { force: true });
  let said = "";
  try {
    said = execFileSync(PY, ["-m", "agora.worker", "--once"], { cwd: join(ROOT, "services"), env: { ...env, ...current }, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], timeout: 300_000 });
  } catch (e) {
    said = `${e.stdout ?? ""}\n${e.stderr ?? ""}\nTraceback (most recent call last)\nError: worker --once ended with ${e.status ?? e.signal}`;
  }
  writeFileSync(join(STATE, "worker-once.log"), said);
  return logFaults("worker-once.log");
}
/** Made-up members for the empty screens (scripts/discovery_seed.py). */
export function seedPeople() {
  const said = execFileSync(PY, [join(ROOT, "scripts/discovery_seed.py"), "seed", "alone"], { env: { ...env, ...current }, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  return JSON.parse(said.trim().split("\n").pop());
}
