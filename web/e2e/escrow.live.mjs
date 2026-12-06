// Live check of the review-736d350 round-2 fixes in a real browser against the REAL API (scripts/live_escrow.sh):
// the escrow web flow end to end for a card deal (stripe-mock; the harness signs the processor's webhook) and a
// Bitcoin deal (Bitcoin Core regtest: each person's key lives in their own throwaway wallet, PSBTs are downloaded,
// signed outside Agora and uploaded), the named arbiter's view, Home without a linked feed, the Blind Spot opt-in,
// notification links and a registry item action that used the wrong key. Exit code = number of failed steps.
//   AGORA_LIVE_WEB_URL, AGORA_LIVE_API_URL, AGORA_LIVE_KEYCLOAK_URL, AGORA_LIVE_WEB_PASSWORD, LIVE_ESCROW_PY,
//   LIVE_ESCROW_HELPER, LIVE_WEB_DB
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const env = process.env;
const WEB = env.AGORA_LIVE_WEB_URL;
const API = env.AGORA_LIVE_API_URL;
const KC = env.AGORA_LIVE_KEYCLOAK_URL;
const PASSWORD = env.AGORA_LIVE_WEB_PASSWORD;
const SHOTS = env.AGORA_LIVE_WEB_SHOTS;
if (!(WEB && API && KC && PASSWORD && env.LIVE_ESCROW_HELPER)) {
  console.log("SKIP: needs the live-local + money harness (scripts/live_escrow.sh)");
  process.exit(0);
}
const { chromium } = require("playwright");
const RUN = Date.now().toString(36).slice(-5);
const TMP = mkdtempSync(join(tmpdir(), "agora-escrow-e2e-"));
const results = [];
const check = (c, m) => { if (!c) throw new Error(m); };

async function step(name, fn) {
  try {
    await fn();
    results.push({ name, ok: true });
    console.log(`PASS ${name}`);
  } catch (e) {
    results.push({ name, ok: false, why: String(e?.message ?? e).split("\n")[0] });
    console.log(`FAIL ${name}: ${String(e?.message ?? e).split("\n").slice(0, 3).join(" | ")}`);
  }
}
const helper = (...args) => execFileSync(env.LIVE_ESCROW_PY, [env.LIVE_ESCROW_HELPER, ...args], { encoding: "utf8" }).trim();
const sql = (q) => execFileSync("docker", ["compose", "-f", new URL("../../infra/live-local/compose.yml", import.meta.url).pathname,
  "exec", "-T", "db", "psql", "-U", "agora", "-d", env.LIVE_WEB_DB ?? "agora_review2", "-tAc", q], { encoding: "utf8" }).trim();
const shot = (m, name) => (SHOTS ? m.page.screenshot({ path: join(SHOTS, `escrow-${name}.png`), fullPage: true }) : null);

async function member(browser, username) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`  [${username}] page error: ${e.message}`));
  page.on("dialog", (d) => d.accept("Delivered: notebook and report"));  // delivery note prompt, danger confirms
  return { context, page, username };
}

async function apiAs(page, method, path, body) {
  return page.evaluate(async ({ api, method, path, body }) => {
    const s = JSON.parse(sessionStorage.getItem("agora.session") || "null");
    const r = await fetch(`${api}/v1${path}`, { method, headers: { Authorization: `Bearer ${s?.accessToken}`,
      "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, body: await r.json().catch(() => null) };
  }, { api: API, method, path, body });
}

/** A response wait whose rejection is handled even if a later line throws first. */
function waitResp(page, pred, timeout = 30000) {
  const p = page.waitForResponse(pred, { timeout });
  p.catch(() => {});
  return p;
}

async function signIn(m) {
  const { page } = m;
  await page.goto(`${WEB}/signin`);
  await page.getByRole("button", { name: /Google, Apple or email/ }).click();
  await page.waitForURL((u) => u.href.startsWith(KC), { timeout: 20000 });
  await page.fill("#username", m.username);
  await page.fill("#password", PASSWORD);
  await page.click("#kc-login");
  const adult = page.getByLabel(/18 years or older/);
  await Promise.race([adult.waitFor({ timeout: 30000 }),
    page.waitForURL(/\/onboarding|\/home|\/discover/, { timeout: 30000 })]).catch(() => {});
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(1500);  // the gate can flash while the account loads
  if (await adult.isVisible()) {  // a rerun on the same database has already answered the 18+ question
    await adult.check();
    await page.getByRole("button", { name: "Continue" }).click();
  }
  await page.waitForURL(/\/onboarding|\/home|\/discover/, { timeout: 20000 });
  for (const [s, data] of [["basics", { display_name: `${m.username} ${RUN}`, bio: "Escrow live check." }],
    ["research", { fields: ["Ecology"], methods: ["Bayesian inference"], topics: ["soil fungi"] }],
    ["goals", { career_stage: "postdoc", goals: ["collaborator"] }],
    ["open", { open_questions: ["How do fungal networks respond to drought?"] }]]) {
    const r = await apiAs(page, "PUT", "/profile/onboarding", { step: s, data });
    check(r.status < 300, `onboarding ${s}: ${r.status} ${JSON.stringify(r.body)}`);
  }
  m.id = (await apiAs(page, "GET", "/account/me")).body.user_id;
}

const deal = async (m, id) => (await apiAs(m.page, "GET", `/escrow/deals/${id}`)).body;
async function openDeal(m, id) {
  await m.page.goto(`${WEB}/escrow/${id}`);
  await m.page.getByRole("article", { name: "Deal Card" }).waitFor({ timeout: 20000 });
}
async function click(m, name, urlPart) {
  const resp = waitResp(m.page, (r) => r.url().startsWith(API) && r.url().includes(urlPart) && r.request().method() !== "GET");
  await m.page.getByRole("button", { name, exact: true }).click();
  const r = await resp;
  check(r.status() < 300, `${name}: ${r.status()} ${(await r.text()).slice(0, 300)}`);
  await m.page.waitForLoadState("networkidle");
  return r;
}
async function createDeal(m, { title, seller, arbiter, rail, milestones }) {
  const { page } = m;
  await page.goto(`${WEB}/escrow`);
  await page.getByRole("button", { name: "New deal" }).click();
  await page.getByLabel("Title").fill(title);
  await page.getByLabel("Seller (user id)").fill(seller);
  await page.getByLabel("Deliverable").fill("R notebook reproducing Table 2");
  await page.getByLabel(/Named arbiter/).fill(arbiter);
  await page.getByLabel("Payment").selectOption(rail);
  if (rail === "card") check(await page.getByLabel("Currency", { exact: true }).inputValue() === "USD", "card currency default is not USD");
  await page.getByLabel(/Milestones/).fill(milestones);
  const resp = waitResp(page, (r) => r.url() === `${API}/v1/escrow/deals` && r.request().method() === "POST");
  await page.getByRole("button", { name: "Create draft deal" }).click();
  const r = await resp;
  check(r.status() < 300, `create: ${r.status()} ${(await r.text()).slice(0, 300)}`);
  return (await r.json()).id;
}
/** Download the pending PSBT, sign it in this person's own (harness) wallet, upload it and send it. */
async function cosign(m, role, dealId) {
  const { page } = m;
  await openDeal(m, dealId);
  const dl = page.waitForEvent("download"); dl.catch(() => {});
  await page.getByRole("button", { name: "Download PSBT" }).click();
  const file = join(TMP, `${role}-${RUN}.psbt.txt`);
  await (await dl).saveAs(file);
  const signed = join(TMP, `${role}-${RUN}.signed.txt`);
  helper("sign", role, file, signed);
  await page.locator('input[type="file"]').setInputFiles(signed);
  await page.getByLabel("Signed PSBT (base64)").evaluate((t) => t.value.length > 0 || null);
  await click(m, "Send my signature", "/cosign");
}

const browser = await chromium.launch();
const ada = await member(browser, "weblive-ada");
const bea = await member(browser, "weblive-bea");
const cy = await member(browser, "review2-cy");
const st = {};

await step("ada, bea and cy (arbiter) sign in", async () => { await signIn(ada); await signIn(bea); await signIn(cy); });

await step("Home without a linked feed shows 'Connect your feed', no error (finding 11)", async () => {
  const { page } = ada;
  const home = waitResp(page, (r) => r.url().includes("/v1/feed/home"));
  await page.goto(`${WEB}/home`);
  check((await home).status() === 200, "GET /feed/home not 200");
  await page.getByRole("heading", { name: "Connect your feed" }).waitFor({ timeout: 15000 });
  const errors = await page.locator(".alert-error").allTextContents();
  check(errors.length === 0, `error shown on Home: ${errors.join(" | ")}`);
  await shot(ada, "home-no-feed");
});
await step("Blind Spot: no AI report without opt-in, card offers to turn AI on (finding 4)", async () => {
  await ada.page.getByRole("link", { name: "Turn on AI features" }).waitFor({ timeout: 15000 });
  const r = await apiAs(ada.page, "GET", "/rosetta/report");
  check(r.status === 200 && r.body.needs_ai_opt_in === true && r.body.items.length === 0, JSON.stringify(r.body));
  check(sql("select count(*) from rosetta_reports") === "0", "a rosetta report was generated");
});

// ---- card deal (stripe-mock) ----
await step("card: ada creates a USD deal naming bea seller and cy arbiter, proposes it", async () => {
  st.card = await createDeal(ada, { title: `Card deal ${RUN}`, seller: bea.id, arbiter: cy.id, rail: "card", milestones: "Analysis | 20" });
  await openDeal(ada, st.card);
  await click(ada, "Propose", "/propose");
});
await step("card: bea's notification links to the deal (finding 14)", async () => {
  await bea.page.goto(`${WEB}/notifications`);
  await bea.page.locator(`a[href="/escrow/${st.card}"]`).first().waitFor({ timeout: 15000 });
});
await step("card: the named arbiter lists, opens and accepts the deal (finding 3)", async () => {
  await cy.page.goto(`${WEB}/escrow`);
  await cy.page.getByRole("link", { name: `Card deal ${RUN}` }).click();
  await cy.page.getByRole("heading", { name: "You were named arbiter" }).waitFor({ timeout: 15000 });
  await shot(cy, "card-arbiter");
  await click(cy, "Accept the arbiter role", "/arbiter/respond");
  check((await deal(cy, st.card)).arbiter.status === "accepted", "arbiter not accepted");
});
await step("card: both sides sign; bea sets up payouts at the partner", async () => {
  for (const m of [ada, bea]) { await openDeal(m, st.card); await click(m, "Sign the Deal Card", "/sign"); }
  await click(bea, "Set up payouts", "/seller-account");
  await bea.page.getByRole("link", { name: /identity steps/ }).waitFor({ timeout: 10000 });
  check((await deal(ada, st.card)).state === "accepted", "deal not accepted");
});
await step("card: ada pays by card; the processor confirms (signed webhook); deal funded", async () => {
  await openDeal(ada, st.card);
  await click(ada, "Pay by card", "/fund");
  await ada.page.getByText(/Payment started with the card partner|Open the payment page/).waitFor({ timeout: 10000 });
  await shot(ada, "card-funding");
  const [hold, acct] = sql(`select hold_ref || '|' || seller_account from escrow_deals where id='${st.card}'`).split("|");
  check(hold.startsWith("pi_") && acct.startsWith("acct_"), `hold ${hold} account ${acct}`);
  helper("card-paid", API, hold, acct, st.card);
  check((await deal(ada, st.card)).state === "funded", "deal not funded after the webhook");
});
await step("card: bea starts and delivers, ada approves; payout made on bea's account", async () => {
  await openDeal(bea, st.card);
  await click(bea, "Start work", "/start");
  await click(bea, "Mark delivered", "/deliver");
  await openDeal(ada, st.card);
  await click(ada, "Approve and release", "/approve");
  const d = await deal(ada, st.card);
  check(d.milestones[0].state === "released" && String(d.milestones[0].payout?.ref ?? "").startsWith("po_"),
    `milestone ${JSON.stringify(d.milestones[0])}`);
  await shot(ada, "card-released");
});

// ---- Bitcoin deal (regtest) ----
await step("btc: ada creates a 0.001 BTC deal (sent as satoshis), proposes it", async () => {
  st.btc = await createDeal(ada, { title: `Bitcoin deal ${RUN}`, seller: bea.id, arbiter: cy.id, rail: "crypto", milestones: "Analysis | 0.001" });
  const d = await deal(ada, st.btc);
  check(d.currency === "BTC" && d.total_minor === 100000 && d.network === "regtest", JSON.stringify(d).slice(0, 300));
  await openDeal(ada, st.btc);
  await click(ada, "Propose", "/propose");
});
await step("btc: cy accepts with its own key; ada and bea register keys and payout addresses; both sign", async () => {
  const keys = Object.fromEntries(["buyer", "seller", "arbiter"].map((r) => [r, JSON.parse(helper("keygen", r))]));
  await openDeal(cy, st.btc);
  await cy.page.getByLabel(/Your public key/).fill(keys.arbiter.pubkey);
  await click(cy, "Accept the arbiter role", "/arbiter/respond");
  for (const [m, role, addr] of [[ada, "buyer", "Refund address"], [bea, "seller", "Payout address"]]) {
    await openDeal(m, st.btc);
    await m.page.getByLabel(/Public key \(compressed/).fill(keys[role].pubkey);
    await m.page.getByLabel(addr).fill(keys[role].payout_address);
    await click(m, "Register key", "/pubkey");
  }
  for (const m of [ada, bea]) { await openDeal(m, st.btc); await click(m, "Sign the Deal Card", "/sign"); }
  const d = await deal(ada, st.btc);
  check(d.state === "accepted" && d.address?.startsWith("bcrt1"), `state ${d.state} address ${d.address}`);
});
await step("btc: ada sees the deposit address, pays it from a wallet, checks the deposit; deal funded", async () => {
  await openDeal(ada, st.btc);
  await click(ada, "Show the deposit address", "/fund");
  const addr = (await ada.page.getByTestId("deposit-address").textContent()).trim();
  check(addr === (await deal(ada, st.btc)).address, "shown address differs from the deal's");
  await shot(ada, "btc-deposit");
  helper("fund", addr, "100000");
  await click(ada, "Check for the deposit", "/check-funding");
  check((await deal(ada, st.btc)).state === "funded", "deal not funded after the deposit");
});
await step("btc: bea delivers, ada approves; both co-sign the release PSBT in their own wallets; broadcast", async () => {
  await openDeal(bea, st.btc);
  await click(bea, "Start work", "/start");
  await click(bea, "Mark delivered", "/deliver");
  await openDeal(ada, st.btc);
  await click(ada, "Approve and release", "/approve");
  await shot(ada, "btc-sign");
  await cosign(ada, "buyer", st.btc);
  await cosign(bea, "seller", st.btc);
  helper("mine", "1");
  const m = (await deal(ada, st.btc)).milestones[0];
  check(m.payout?.txid, `no broadcast: ${JSON.stringify(m)}`);
  console.log(`  milestone ${m.state}, txid ${m.payout.txid}`);
});

// ---- registry item action with a non-"id" key (finding 7) ----
await step("payments: a split plan's Delete button works (plan_id)", async () => {
  const g = await apiAs(ada.page, "POST", "/groups", { name: `Ada solo ${RUN}` });
  check(g.status === 201, `group ${g.status}`);
  const p = await apiAs(ada.page, "POST", `/payments/groups/${g.body.id}/plans`, { mode: "equal", monthly_amount_minor: 2000 });
  check(p.status < 300, `plan ${p.status} ${JSON.stringify(p.body)}`);
  if (p.status === 202) {  // the default charter puts money rules to a vote; ada is the only voter
    const v = await apiAs(ada.page, "POST", `/governance/proposals/${p.body.proposal_id}/vote`, { choice: "yes" });
    check(v.status === 201, `vote ${v.status} ${JSON.stringify(v.body)}`);
  }
  const { page } = ada;
  await page.goto(`${WEB}/payments`);
  await page.locator("#group-picker option", { hasText: `Ada solo ${RUN}` }).waitFor({ state: "attached", timeout: 15000 });
  await page.selectOption("#group-picker", { label: `Ada solo ${RUN}` });
  const section = page.getByRole("region", { name: "Split plans" });
  const resp = waitResp(page, (r) => r.url().includes("/v1/payments/plans/") && r.request().method() === "DELETE");
  await section.getByRole("button", { name: "Delete" }).first().click();
  const r = await resp;
  check(r.status() < 300, `DELETE -> ${r.status()} ${await r.text()}`);
});

await browser.close();
writeFileSync(join(TMP, "results.json"), JSON.stringify(results, null, 1));
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
for (const f of failed) console.log(`  FAIL ${f.name}: ${f.why}`);
process.exit(failed.length);
