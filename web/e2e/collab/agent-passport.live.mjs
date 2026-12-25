// Agent Passport on the real API: the passport of an agent (public page, checking, an altered copy, withdrawing), an
// allowance with a payment above it that the owner approves on screen, and terms another member reads. The payment is
// asked for as a paying module does it (jump.py), which needs AGORA_DATABASE_URL.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { API, DESK, fits, PHONE, pick, RUN, start } from "./lib.mjs";

const { member, step, finish } = await start("agent-passport");
const here = fileURLToPath(new URL(".", import.meta.url));
const services = join(here, "../../../services");
const must = (ok, why) => { if (!ok) throw new Error(why); };
const shot = (m, name) => process.env.AGORA_LIVE_SHOTS && m.page.screenshot({ path: join(process.env.AGORA_LIVE_SHOTS, `pass-${name}.png`), fullPage: true });
const ada = await member("u_ada", DESK), bea = await member("u_bea", DESK);
const p = ada.page, NAME = `Passport ${RUN}`;
const agent = (await ada.api("POST", "/byoagent/agents", { name: NAME })).body.id;
const spend = (minor, who = "u_bea") => JSON.parse(execFileSync(process.env.AGORA_LIVE_PYTHON ?? join(services, ".venv/bin/python"),
  [join(here, "jump.py"), "spend", agent, String(minor), "escrow:dataset:USD", who], { env: { ...process.env, PYTHONPATH: services }, encoding: "utf8" }).trim().split("\n").at(-1));
const card = p.getByRole("listitem").filter({ has: p.getByRole("heading", { name: NAME, level: 2 }) });
const open = async (panel) => { await ada.go("/agent-passport"); await card.getByRole("button", { name: panel, exact: true }).click(); };
const check = async (m, text) => {
  await m.go("/agent-passport?tab=check");
  await m.page.getByLabel("Passport link or signed copy").fill(text);
  await m.page.getByRole("button", { name: "Check", exact: true }).click();
};
const verdict = (m, name) => m.page.getByRole("heading", { name }).waitFor();
let link = "", copy = "";

await step("the owner sees the passport, its public page and a signed copy", async () => {
  await open("Passport");
  const a = card.getByRole("link", { name: /\/v1\/passport\// });
  link = await a.getAttribute("href");
  await card.getByText("Answers to").waitFor();
  await shot(ada, "own");
  const [d] = await Promise.all([p.waitForEvent("download"), card.getByRole("button", { name: "Save a signed copy" }).click()]);
  copy = readFileSync(await d.path(), "utf8");
  const [pub] = await Promise.all([ada.page.context().waitForEvent("page"), a.click()]);
  await pub.getByRole("heading", { name: new RegExp(NAME) }).waitFor();
  if (process.env.AGORA_LIVE_SHOTS) await pub.screenshot({ path: join(process.env.AGORA_LIVE_SHOTS, "pass-public.png"), fullPage: true });
  must(!/u_ada|example\.org/.test(await pub.content()), "the public page shows an id or address");
  await pub.close();
});
await step("another member checks the link, the copy and an altered copy", async () => {
  await check(bea, link);
  await verdict(bea, "Real, and it still counts");
  await shot(bea, "check-link");
  await check(bea, copy);
  await verdict(bea, "Real, and it still counts");
  await check(bea, copy.replace(NAME, "Passport of somebody else"));
  await verdict(bea, "Do not trust this");
  await shot(bea, "check-altered");
  await check(bea, "https://example.org/v1/passport/x");
  await bea.page.getByText(/does not lead to Agora/).waitFor();
});
await step("an allowance: refused when wrong, then saved", async () => {
  await open("Allowance");
  await card.getByLabel(/For one payment/).fill("20");
  await card.getByLabel(/For one day/).fill("10");
  await card.getByLabel(/For one month/).fill("100");
  await card.getByRole("button", { name: "Save allowance" }).click();
  await card.getByText(/cannot be above/).waitFor();
  await card.getByLabel(/For one day/).fill("40");
  await card.getByLabel("Deals for datasets").check();
  await card.getByLabel("Bea Live").check();
  await shot(ada, "allowance");
  await card.getByRole("button", { name: "Save allowance" }).click();
  await card.getByText(/May spend up to/).waitFor();
});
await step("inside the limits it just happens; above them the owner is asked and says yes once", async () => {
  must(spend(1500).allowed, "a payment inside the allowance was refused");
  must(!spend(1500, "u_cy").allowed, "a person who is not on the list was paid");
  const asked = spend(3000);
  must(asked.needs_human && !asked.allowed, JSON.stringify(asked));
  await ada.go("/notifications");
  await p.getByRole("link", { name: /wants to spend money/ }).first().click();
  const row = p.getByRole("listitem").filter({ hasText: NAME }).filter({ hasText: "30.00" });
  await row.getByRole("button", { name: "Approve" }).click();
  await shot(ada, "approvals");
  await row.getByRole("button", { name: "Approve once" }).click();
  await p.getByText(/Approved, not used yet/).first().waitFor();
  must(spend(3000).allowed, "the approved payment did not go through");
  must(!spend(3000).allowed, "one yes was used twice");
  await p.getByRole("button", { name: new RegExp(`Say no to .*30.00 for ${NAME}`) }).waitFor({ timeout: 1 }).catch(() => ada.go("/agent-passport?tab=approvals"));
  await p.getByRole("button", { name: new RegExp(`Say no to .*30.00 for ${NAME}`) }).click();
  await p.getByText("You said no", { exact: false }).first().waitFor();
  must(!spend(3000).needs_human, "it asked again after a no");
});
await step("payments are listed and an amount can be given back", async () => {
  await open("Payments");
  await card.getByText(/approved by you/).waitFor();
  await shot(ada, "payments");
  await card.getByRole("button", { name: "Give back" }).first().click();
  await card.getByRole("button", { name: "Give it back" }).click();
  await card.getByText(/Given back/).waitFor();
});
await step("withdrawn: link and copy stop counting; shared again: only new copies count", async () => {
  await open("Passport");
  await card.getByRole("button", { name: "Withdraw passport" }).click();
  await card.getByRole("button", { name: "Withdraw it" }).click();
  await card.getByRole("button", { name: "Share it again" }).waitFor();
  must((await fetch(link)).status === 404, "the public page still opens");
  bea.expected.push(/^404 GET \/v1\/passport\//);
  await check(bea, link);
  await bea.page.getByText(/no passport at this link/).waitFor();
  await check(bea, copy);
  await verdict(bea, "Real, but it no longer counts");
  await shot(bea, "check-withdrawn");
  await p.waitForTimeout(15000);  // this walk asks a lot: stay under the per-member rate limit
  await card.getByRole("button", { name: "Share it again" }).click();
  await card.getByRole("button", { name: "Withdraw passport" }).waitFor();
  await check(bea, link);
  await verdict(bea, "Real, and it still counts");
  await check(bea, copy);
  await verdict(bea, "Real, but it no longer counts");
});
await step("terms: published, read by another member, taken down", async () => {
  await ada.go("/agent-passport?tab=terms");
  await p.getByLabel("What they can ask for").first().fill(`A question about soil ${RUN}`);
  await p.getByLabel("Price").first().fill("12.50");
  await p.getByRole("button", { name: /^(Publish|Save changes)$/ }).click();
  await p.getByText(/^Published, last changed/).waitFor();
  await shot(ada, "terms");
  bea.expected.push(/^404 GET \/v1\/passport\/terms\//);
  await bea.go("/agent-passport?tab=terms");
  await pick(bea.page, "Person or group", "Ada Live");
  await bea.page.getByText(`A question about soil ${RUN}`).waitFor();
  await shot(bea, "terms-read");
  await p.getByRole("button", { name: "Take down" }).click();
  await p.getByRole("button", { name: "Take it down" }).click();
  await p.getByText(/Your last card is kept here/).waitFor();
  await pick(bea.page, "Person or group", "Cy Live");
  await pick(bea.page, "Person or group", "Ada Live");
  await bea.page.getByText("No card is published there.").waitFor();
});
await step("the screens fit a phone; a stopped agent says so", async () => {
  const phone = await member("u_ada", PHONE);
  for (const tab of ["agents", "approvals", "terms", "check"]) { await phone.go(`/agent-passport?tab=${tab}`); await fits(phone.page); await shot(phone, `phone-${tab}`); }
  must((await ada.api("DELETE", `/byoagent/agents/${agent}`)).status < 300, "could not stop the agent");
  await check(bea, link);
  await verdict(bea, "Real, but it no longer counts");
  must((await (await fetch(`${API}/v1/passport/${agent}?format=html`)).text()).includes("has been stopped"), "the public page does not say it is stopped");
});
await finish();
