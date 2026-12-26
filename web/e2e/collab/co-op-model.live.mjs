// Co-op Model, live: three groups found a co-op, join by vote, bring and check data, train one round with an outside
// record and one in a Neutral Ground room, release, license, split income, and one group leaves.
import { PHONE, RUN, fits, payTest, start } from "./lib.mjs";

const { member, step, finish } = await start("co-op-model");
const SHOTS = process.env.AGORA_LIVE_SHOTS;
const shot = (m, name) => (SHOTS ? m.page.screenshot({ path: `${SHOTS}/coop-${name}.png`, fullPage: true }) : null);
const must = (cond, text) => { if (!cond) throw new Error(text); };
const ada = await member("u_ada"), bea = await member("u_bea"), cy = await member("u_cy");
const staff = await member("u_ada:admin");
const name = `co-op-model ${RUN}`;
const HOME = `co-op-model home ${RUN}`;  // Ada's own new group: it founds the co-op and rents the server
let coop = "";
const btn = (m, label, exact = true) => m.page.getByRole("button", { name: label, exact });
const ok = (r) => { must(r.status < 300, `setup: ${r.status} ${JSON.stringify(r.body)}`); return r.body; };
const text = (m, t) => m.page.getByText(t).first();
async function sure(m, label, yes) {
  await btn(m, label).first().click();
  await m.page.getByRole("group").getByRole("button", { name: yes, exact: true }).click();
}
async function pick(m, label, option) {
  await m.page.getByRole("combobox", { name: label }).click();
  await m.page.getByRole("option", { name: option }).first().click();
}
const file = (n, what = "data") => ({ name: `${n}.csv`, mimeType: "text/csv", buffer: Buffer.from(`${what} ${n} ${RUN}`) });
const open = async (m, tab = "") => { await m.go(`/co-op-model?coop=${coop}${tab && `&tab=${tab}`}`); await m.page.getByRole("tab", { name: "Overview" }).waitFor(); };
/** The newest open vote gets a yes from each; it takes effect with the last one. */
async function yes(...who) {
  for (const m of who) {
    await open(m, "votes");
    await btn(m, "Vote yes").first().click();
    await btn(m, "Vote yes").waitFor({ state: "detached" });
  }
}
async function join(m, group) {
  await open(ada, "members");
  await pick(ada, "Person", new RegExp(`^${m.id === "u_bea" ? "Bea" : "Cy"} Live`));
  await btn(ada, "Invite").click();
  await text(ada, /is invited\./).waitFor();
  await m.go("/notifications");
  await m.page.locator('main a[href="/co-op-model"]').first().click();
  const card = m.page.getByRole("listitem").filter({ has: m.page.getByRole("heading", { name }) });
  await card.getByText("Read the rules", { exact: true }).click();
  await shot(m, `invited-${m.id}`);
  await card.getByRole("checkbox").check();
  await card.getByRole("button", { name: "Apply with this group" }).click();
  await text(m, new RegExp(`${group} applied to ${name}`)).waitFor();
  await ada.go("/notifications");
  await ada.page.locator(`main a[href="/co-op-model?coop=${coop}&tab=members"]`).first().click();
  await btn(ada, `Open a vote on ${group}`).click();
  await btn(ada, "Vote yes").waitFor();
}
async function addData(m, label, count, checker) {
  await open(m, "data");
  await btn(m, "Add data").click();
  await m.page.getByLabel("Name of the dataset").fill(label);
  await m.page.getByLabel("Number of records").fill(String(count));
  await m.page.getByLabel("Why your group may share it").fill("We collected it ourselves.");
  await pick(m, "Is it about people", "No");
  await m.page.getByLabel("The data file").setInputFiles(file(label));
  await text(m, /is ready\.$/).waitFor();
  await btn(m, "Add it").click();
  await m.page.getByRole("heading", { name: label }).waitFor();
  await open(checker, "data");
  await checker.page.getByRole("listitem").filter({ has: checker.page.getByRole("heading", { name: label }) }).getByRole("button", { name: "Looks right" }).click();
  await btn(checker, "Looks right").waitFor({ state: "detached" });
}

let server = null;
/** A pretend server for Ada's group, paid from a test wallet. */
async function rentServer(gid) {
  const admin_keys = [{ user_id: "u_ada", public_key: "age1qyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqs3290gq" }];
  server = ok(await ada.api("POST", `/workspaces/groups/${gid}`, { provider: "fake", region: "ams", plan: "small-1c-2g", template: "mix", admin_keys }));
  await payTest(ok(await ada.api("POST", `/payments/wallets/${server.wallet_id}/checkout`, { amount_minor: server.monthly_price_minor, method: "card" })));
  for (let n = 0; n < 2; n += 1) ok(await staff.api("POST", "/workspaces/admin/tick"));
}

await step("Ada starts a co-op", async () => {
  await rentServer(ok(await ada.api("POST", "/groups", { name: HOME })).id);
  await ada.go("/co-op-model");
  await btn(ada, "Start a co-op").click();
  await pick(ada, "Your group", HOME);
  await ada.page.getByLabel("Name", { exact: true }).fill(name);
  await ada.page.getByLabel("What the model is for").fill("Predict drought from soil microbes");
  await ada.page.getByLabel("Days of notice before a group is out").fill("0");
  await pick(ada, "Data of a group that leaves", /confirm they deleted copies/);
  await shot(ada, "found");
  await ada.page.locator("form").getByRole("button", { name: "Start the co-op" }).click();
  await ada.page.waitForURL(/coop=/);
  coop = new URL(ada.page.url()).searchParams.get("coop");
  await text(ada, "About this co-op").waitFor();
  await shot(ada, "overview");
});
await step("Bea and Cy are invited, apply, and are voted in", async () => {
  await join(bea, "Bea reef lab");
  await yes(ada);
  await join(cy, "Cy soil lab");
  await shot(ada, "vote");
  await yes(ada, bea);
  await cy.go("/notifications");
  await cy.page.locator(`main a[href="/co-op-model?coop=${coop}"]`).first().click();
  await text(cy, `${HOME}, Bea reef lab, Cy soil lab`).waitFor();
});
await step("each group adds data and another group checks it", async () => {
  await addData(ada, "soil", 100, bea);
  await addData(bea, "reef", 200, ada);
  await addData(cy, "clay", 100, ada);
  await shot(ada, "data");
});
async function startRound(m, place, ...voters) {
  await open(m, "rounds");
  await m.page.getByRole("radio", { name: place }).check();
  await btn(m, "Put it to a vote").click();
  await btn(m, "Vote yes").waitFor();
  await yes(...voters);
}
await step("a round on a private server: one group records the result, another checks it", async () => {
  await open(ada, "rounds");
  await shot(ada, "round-form");
  await startRound(ada, "Our group’s private server", ada, bea, cy);
  await open(bea, "rounds");
  await shot(bea, "round");
  await btn(bea, "Record the result").click();
  await bea.page.getByLabel("The trained model file").setInputFiles(file("m1", "model"));
  await text(bea, /is ready\.$/).waitFor();
  await bea.page.getByLabel("How and where it was trained").fill("On our own machine, ten epochs.");
  await btn(bea, "Record it").click();
  await text(bea, "Result waits for a second group").waitFor();
  await ada.go("/notifications");
  await ada.page.locator(`main a[href="/co-op-model?coop=${coop}&tab=rounds"]`).first().click();
  await btn(ada, "Check the result").click();
  await ada.page.getByLabel("Your copy of the model file").setInputFiles(file("other", "model"));
  await text(ada, /is ready\.$/).waitFor();
  await btn(ada, "Confirm it is the same file").click();
  await text(ada, /Your file is not the one that was recorded/).waitFor();
  await ada.page.getByLabel("Your copy of the model file").setInputFiles(file("m1", "model"));
  await text(ada, "Fingerprint of m1.csv is ready.").waitFor();
  await btn(ada, "Confirm it is the same file").click();
  await ada.page.getByRole("main").getByText("Finished", { exact: true }).first().waitFor();
});
await step("release, licence and income by vote", async () => {
  await open(ada, "models");
  await shot(ada, "model");
  await sure(ada, "Ask to release it", "Open the vote");
  await btn(ada, "Vote yes").waitFor();
  await yes(ada, bea, cy);
  await open(bea, "models");
  await btn(bea, "License it to someone").click();
  await bea.page.getByLabel("Who gets it").fill("River Institute");
  await bea.page.getByLabel("Terms").fill("Research use only, one year.");
  await btn(bea, "Put it to a vote").click();
  await yes(ada, bea, cy);
  await open(cy, "models");
  await text(cy, "River Institute, version 1").waitFor();
  await btn(cy, "Split income").click();
  await cy.page.getByLabel("Amount").fill("1000");
  await btn(cy, "Show the split").click();
  await text(cy, "Kept by the co-op").waitFor();
  await btn(cy, "Put it to a vote").click();
  await yes(ada, bea, cy);
  await open(ada, "models");
  await text(ada, "Income statements").waitFor();
  await text(ada, "450.00 CAD").waitFor();
  await shot(ada, "income");
});
await step("a vote can be lost and taken back; Neutral Ground needs exactly two groups", async () => {
  await open(cy, "members");
  await sure(cy, "Close the co-op", "Open the vote");
  await sure(cy, "Take this vote back", "Take it back");
  await text(cy, "Taken back").waitFor();
  await open(ada, "rounds");
  must(await ada.page.getByRole("radio", { name: "A Neutral Ground room" }).isDisabled(), "Neutral Ground offered for three groups");
  await text(ada, /exactly two groups/).waitFor();
});
await step("Cy's group leaves; the others confirm they deleted its data", async () => {
  await open(cy, "members");
  await shot(cy, "leaving");
  await sure(cy, "Leave the co-op", "Leave");
  await cy.page.waitForURL(/co-op-model$/);
  await text(cy, "Co-ops we left").waitFor();
  await shot(cy, "left");
  for (const m of [ada, bea]) {
    await m.go("/notifications");
    await m.page.locator(`main a[href="/co-op-model?coop=${coop}&tab=data"]`).first().click();
    await m.page.getByRole("heading", { name: "Delete the data of Cy soil lab" }).waitFor();
    await shot(m, `delete-${m.id}`);
    await sure(m, "We deleted our copies", "Yes, all deleted");
    await btn(m, "We deleted our copies").waitFor({ state: "detached" });
  }
  cy.expected.push(/404 GET \/v1\/coopmodel/);
  await cy.go(`/co-op-model?coop=${coop}`);
  await text(cy, "This co-op is not open to you").waitFor();
});
/** In the room: accept, bring a file each, one program that "trains", both sign, download. */
async function roomRound() {
  const inRoom = async (m) => { await open(m, "rounds"); await m.page.getByRole("link", { name: "Open the room of this round" }).first().click(); await text(m, /training round/).waitFor(); };
  const bring = async (m, n) => { await m.page.getByLabel("Add files").setInputFiles(file(n)); await btn(m, "Add this file to the room").click(); await btn(m, `Remove ${n}.csv`).waitFor(); };
  await inRoom(bea);
  await btn(bea, "Accept and open the room").click();
  await bea.page.getByLabel("Add files").waitFor({ timeout: 60000 });
  await bring(bea, "reef");
  await inRoom(ada);
  await bring(ada, "soil");
  await btn(ada, "Propose a program").click();
  await ada.page.getByLabel("What does it do?").fill("Trains the model");
  await ada.page.getByLabel("The program (Python)").fill('open("/out/result.txt", "w").write(open("/in/a/soil.csv").read() + open("/in/b/reef.csv").read())');
  await btn(ada, "Send for approval").click();
  await text(ada, "Your group approved it. Waiting for the other group.").waitFor();
  await inRoom(bea);
  await sure(bea, "Approve and run", "Approve and run");
  await btn(bea, "Sign").waitFor({ timeout: 120000 });
  await sure(bea, "Sign", "Sign");
  await btn(bea, "Take back and decline").waitFor();
  await inRoom(ada);
  await sure(ada, "Sign", "Sign");
  const [d] = await Promise.all([ada.page.waitForEvent("download"), ada.page.getByRole("button", { name: /^Download/ }).click()]);
  return d.path();
}
await step("the two groups left train in a Neutral Ground room; Agora itself proves the file", async () => {
  await startRound(ada, "A Neutral Ground room", ada, bea);
  const path = await roomRound();
  await open(ada, "rounds");
  await btn(ada, "Record the result").first().click();
  await ada.page.getByLabel("The trained model file").setInputFiles(path);
  await text(ada, /is ready\.$/).waitFor();
  await btn(ada, "Record it").click();
  await btn(ada, "Record it").waitFor({ state: "detached" });
  await open(ada, "models");
  await text(ada, /came out of the Neutral Ground room/).waitFor();
  await shot(ada, "ng-model");
});
await step("the screens fit a phone", async () => {
  const phone = await member("u_bea", PHONE);
  await phone.go("/co-op-model");
  await fits(phone.page);
  for (const t of ["", "votes", "data", "rounds", "models", "members"]) {
    await open(phone, t);
    await phone.page.waitForLoadState("networkidle");
    await fits(phone.page);
    await shot(phone, `phone-${t || "overview"}`);
  }
});
await step("the co-op is closed by vote and stays readable", async () => {
  await open(ada, "members");
  await sure(ada, "Close the co-op", "Open the vote");
  await yes(ada, bea);
  await open(bea);
  await text(bea, /This co-op is closed/).waitFor();
  const asked = ok(await ada.api("POST", `/workspaces/${server.id}/end`));  // tidy up: Ada is alone in that group
  ok(await ada.api("POST", `/governance/proposals/${asked.proposal.id}/vote`, { choice: "yes" }));
});
await finish();
