// Workspaces, live (test hosting provider): order, pay from a test wallet, reach running, keys, devices, costs, tools,
// money running out and coming back, ending by vote. The group's own machine and the staff list: workspaces-own.live.mjs.
import { execFileSync } from "node:child_process";
import { PHONE, RUN, fits, payTest, start } from "./lib.mjs";

const { member, step, finish } = await start("workspaces");
const SHOTS = process.env.AGORA_LIVE_SHOTS;
const shot = (m, name) => (SHOTS ? m.page.screenshot({ path: `${SHOTS}/ws-${name}.png`, fullPage: true }) : null);
const must = (cond, text) => { if (!cond) throw new Error(text); };
const ada = await member("u_ada"), dee = await member("u_dee"), staff = await member("u_ada:admin");
const group = `workspaces ${RUN}`;
const btn = (m, name, exact = true) => m.page.getByRole("button", { name, exact });
const text = (m, t) => m.page.getByText(t).first();
const ok = (r) => { must(r.status < 300, `setup: ${r.status} ${JSON.stringify(r.body)}`); return r.body; };
const tick = async () => ok(await staff.api("POST", "/workspaces/admin/tick"));
async function sure(m, label, yes) {
  await btn(m, label).first().click();
  await m.page.getByRole("group").getByRole("button", { name: yes, exact: true }).click();
}
/** A group of Ada (admin) and Dee (member). */
async function newGroup(name) {
  const g = ok(await ada.api("POST", "/groups", { name, member_ids: ["u_dee"] }));
  for (const i of ok(await dee.api("GET", "/groups/invites/mine")).filter((x) => (x.group_id ?? x.group?.id) === g.id)) ok(await dee.api("POST", `/groups/invites/${i.id ?? i.invite_id}/accept`));
  must(ok(await ada.api("GET", `/groups/${g.id}/members`)).some((x) => x.user_id === "u_dee"), "Dee is not in the group");
  return g.id;
}
let gid = "", ws = "";
const open = async (m, tab = "overview", id = ws) => { await m.go(`/workspaces?w=${id}&tab=${tab}`); await m.page.getByRole("tab", { name: "Overview" }).waitFor(); };
async function key(m) {
  await btn(m, "Make my key in this browser").click();
  await m.page.getByRole("checkbox", { name: /I saved my private key/ }).check();
}
/** Pays on the "Add money" form and lets the test payment provider confirm it. */
async function addMoney(m, amount, form = "Add money to the group wallet") {
  const f = m.page.getByRole("form", { name: form });
  if (amount) await f.getByLabel(/^Amount/).fill(amount);
  const [r] = await Promise.all([m.page.waitForResponse((x) => /\/checkout$/.test(x.url()) && x.request().method() === "POST"), f.getByRole("button", { name: "Go to the payment page" }).click()]);
  await text(m, /has no real payment page/).waitFor();
  await payTest(await r.json());
}

await step("Ada orders a server for her group", async () => {
  gid = await newGroup(group);
  await ada.go("/workspaces");
  await shot(ada, "list");
  await ada.page.getByRole("link", { name: `Set up a workspace for ${group}` }).click();
  await btn(ada, "Next").click();
  await ada.page.getByText("Where the server stands").waitFor();
  await shot(ada, "size");
  await btn(ada, "Next").click();
  await ada.page.getByText("Apps on the server").waitFor();
  await ada.page.getByRole("checkbox", { name: /virus|malware/i }).check();
  await shot(ada, "tools");
  await btn(ada, "Next").click();
  await btn(ada, "Next").click();
  await text(ada, /Make a key or paste your public key\./).waitFor();
  await key(ada);
  await shot(ada, "key");
  await btn(ada, "Next").click();
  await ada.page.getByRole("checkbox", { name: /I order this server/ }).check();
  await shot(ada, "review");
  await btn(ada, "Order the server").click();
  await ada.page.waitForURL(/[?&]w=/);
  ws = new URL(ada.page.url()).searchParams.get("w");
  await text(ada, "Waiting for money").waitFor();
  await shot(ada, "waiting");
});
await step("a member pays the first month and the server starts", async () => {
  await open(dee);
  await addMoney(dee, "30");
  await tick(); await tick();
  await ada.go("/notifications");
  await ada.page.locator(`main a[href="/workspaces?w=${ws}"]`).first().click();
  await text(ada, /^Running/).waitFor();
  await text(ada, "Pretend hosting provider (test)").waitFor();
  await shot(ada, "running");
});
await step("keys: a second admin adds a key, a new recovery bundle is made", async () => {
  ok(await ada.api("PUT", `/groups/${gid}/members/u_dee/role`, { role: "admin" }));
  await open(dee, "people");
  await btn(dee, "Add my key").click();
  await key(dee);
  await btn(dee, "Register this key").click();
  await btn(dee, "Show the steps").click();
  await text(dee, "Save this list of keys on the server").waitFor();
  await shot(dee, "people");
  await btn(dee, "I ran it, it worked").click();
  await btn(dee, "Show the steps").waitFor({ state: "detached" });
  await btn(dee, "Save the rule").click();
  await text(dee, "Any 2 of 2 pieces together open the recovery secret.").waitFor();
  await btn(dee, "Ask for a copy of my files").click();
  await text(dee, "Waiting for a group admin").waitFor();
  await open(ada, "people");
  await btn(ada, "Mark as done").click();
  await btn(ada, "Mark as done").waitFor({ state: "detached" });
  await open(dee, "people");
  await text(dee, "Done: ask the admin for the file").waitFor();
});
await step("devices: add one, see the command, remove it", async () => {
  await open(dee, "devices");
  await dee.page.getByLabel("Name of the device").fill("Field laptop");
  await btn(dee, "Add this device").click();
  await text(dee, /tailscale up --login-server/).waitFor();
  await shot(dee, "devices");
  await btn(dee, "Done, check the connection").click();
  await sure(dee, "Remove", "Remove the device");
  await text(dee, "You have not added a device yet.").waitFor();
});
await step("costs: who pays what, use, help, the shared fund", async () => {
  await open(ada, "costs");
  await text(ada, "USD 18.00").waitFor();
  await btn(ada, "Change who pays what").click();
  await ada.page.getByRole("radio", { name: /By use/ }).check();
  await btn(ada, "Save").click();
  const use = ada.page.getByRole("form", { name: "Record use" });
  await use.getByLabel("Ada Live").fill("3");
  await use.getByLabel("Dee Live").fill("1");
  await use.getByRole("button", { name: "Record" }).click();
  await ada.page.getByRole("list", { name: "Parts per month" }).getByText("USD 3.00").waitFor();
  await addMoney(ada, "10", "Add money to your own wallet");
  await ada.page.getByRole("form", { name: "Help someone" }).getByLabel(/Up to/).fill("2");
  await btn(ada, "Help with their part").click();
  await text(ada, "Up to USD 2.00 a month").waitFor();
  await sure(ada, "Collect this month's help", "Collect");
  await open(ada, "costs");
  await text(ada, "USD 20.00").waitFor();
  await ada.page.getByRole("form", { name: "Give to the shared fund" }).getByLabel(/Amount/).fill("1");
  await btn(ada, "Give").click();
  await text(ada, "Given. Thank you").waitFor();
  await shot(ada, "costs");
});
await step("tools: the firewall needs a reason; new upload rules go to a vote", async () => {
  await open(ada, "tools");
  await btn(ada, "Switch it off").click();
  await text(ada, "Say why it is switched off.").waitFor();
  await ada.page.getByLabel("Why switch it off?").fill("It blocks our instrument");
  await btn(ada, "Switch it off").click();
  await text(ada, /Reason: "It blocks our instrument"/).waitFor();
  await btn(ada, "Change the rules").click();
  await ada.page.getByRole("checkbox", { name: /hidden details|metadata|author/i }).first().check();
  await btn(ada, "Suggest these rules").click();
  await text(ada, "The group votes on the new rules.").waitFor();
  await btn(ada, "Vote yes").click();
  await open(dee, "tools");
  await btn(dee, "Vote yes").click();
  await btn(dee, "Vote yes").waitFor({ state: "detached" });
  await open(ada, "tools");
  must((await ada.page.getByRole("listitem").filter({ hasText: /hidden details/i }).count()) > 0, "the new rule is not in place after the vote");
  await shot(ada, "tools-tab");
});
await step("money runs out: reminder, overdue, switched off; paid again: running", async () => {
  if (!process.env.AGORA_LIVE_PSQL) return console.log("  (time jumps need AGORA_LIVE_PSQL, for example 'docker exec DB psql -U postgres NAME -c')");
  const [cmd, ...args] = process.env.AGORA_LIVE_PSQL.split(" ");
  const jump = async (what) => { execFileSync(cmd, [...args, `update workspaces_workspaces set ${what} where id='${ws}'`]); await tick(); await open(dee); };
  await jump("monthly_price_minor=5000, paid_until=now()+interval '3 days'");
  await text(dee, "Running, wallet low").waitFor();
  await shot(dee, "low");
  await jump("paid_until=now()-interval '1 hour'");
  await text(dee, "Payment overdue").waitFor();
  await shot(dee, "grace");
  await jump("grace_until=now()-interval '1 hour'");
  await tick();
  await open(ada);
  await text(ada, "Switched off").waitFor();
  await btn(ada, "Switch on again").click();
  await text(ada, "The group wallet does not hold enough yet.").waitFor();
  await shot(ada, "paused");
  await addMoney(ada, "");
  await btn(ada, "Switch on again").click();
  await text(ada, /The server is running and paid until/).waitFor();
});
await step("the screens fit a phone", async () => {
  const phone = await member("u_dee", PHONE);
  await phone.go("/workspaces");
  await fits(phone.page);
  await shot(phone, "phone-list");
  for (const t of ["overview", "people", "storage", "devices", "costs", "tools", "danger"]) {
    await open(phone, t);
    await fits(phone.page);
    await shot(phone, `phone-${t}`);
  }
});
await step("ending: ask, withdraw, ask again, vote, wiped", async () => {
  await open(ada, "danger");
  await sure(ada, "Ask to end the workspace", "Yes, ask");
  await btn(ada, "Withdraw the request").click();
  await btn(ada, "Ask to end the workspace").waitFor();
  await sure(ada, "Ask to end the workspace", "Yes, ask");
  await text(ada, /asked for this and the group is voting/).waitFor();
  await shot(ada, "ending");
  await open(dee, "danger");
  await btn(dee, "Vote yes").click();
  await text(dee, /You voted yes/).waitFor();
  await open(ada, "danger");
  await btn(ada, "Vote yes").click();
  await btn(ada, "Vote yes").waitFor({ state: "detached" });
  await tick();
  await open(ada);
  await text(ada, /^(Ended|Wiped)/).waitFor();
  await shot(ada, "ended");
});
await finish();
