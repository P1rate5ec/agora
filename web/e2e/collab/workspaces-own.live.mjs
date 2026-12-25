// Workspaces, live: a group's own machine (this script plays the machine), and the staff list of servers that may need help.
import { execFileSync } from "node:child_process";
import { createHash, generateKeyPairSync, sign } from "node:crypto";
import { readFileSync } from "node:fs";
import { API, RUN, payTest, start } from "./lib.mjs";

const { member, step, finish } = await start("workspaces-own");
const SHOTS = process.env.AGORA_LIVE_SHOTS;
const shot = (m, name) => (SHOTS ? m.page.screenshot({ path: `${SHOTS}/wo-${name}.png`, fullPage: true }) : null);
const must = (cond, text) => { if (!cond) throw new Error(text); };
const ada = await member("u_ada"), dee = await member("u_dee"), staff = await member("u_ada:admin");
const btn = (m, name) => m.page.getByRole("button", { name, exact: true });
const text = (m, t) => m.page.getByText(t).first();
const ok = (r) => { must(r.status < 300, `setup: ${r.status} ${JSON.stringify(r.body)}`); return r.body; };
const sha = (x) => createHash("sha256").update(x).digest("hex");
const open = async (m, tab = "overview") => { await m.go(`/workspaces?w=${ws}&tab=${tab}`); await m.page.getByRole("tab", { name: "Overview" }).waitFor(); };
const [cmd, ...args] = (process.env.AGORA_LIVE_PSQL ?? "").split(" ");
const sql = cmd && ((q) => execFileSync(cmd, [...args, q]));
let ws = "", token = "", seq = 0;

/** What the install script and its heartbeat timer do on a real machine. */
const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const signed = (msg) => sign(null, Buffer.from(msg), privateKey).toString("base64");
const post = (path, body, headers = {}) => fetch(`${API}/v1/workspaces/own/${ws}/${path}`, { method: "POST", body, headers: { "content-type": "application/json", ...headers } });
const enrol = (t) => post("enrol", JSON.stringify({ token: t, machine_public_key: publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("base64"), proof: signed(`agora-enrol-v1\n${ws}\n${sha(t)}`) }));
function beat(report, n = ++seq) {
  const body = JSON.stringify(report), ts = Math.floor(Date.now() / 1000);
  return post("heartbeat", body, { "x-agora-seq": String(n), "x-agora-timestamp": String(ts), "x-agora-signature": signed(`agora-heartbeat-v1\n${ws}\n${n}\n${ts}\n${sha(body)}`) });
}
async function newGroup(name) {
  const g = ok(await ada.api("POST", "/groups", { name, member_ids: ["u_dee"] }));
  for (const i of ok(await dee.api("GET", "/groups/invites/mine")).filter((x) => (x.group_id ?? x.group?.id) === g.id)) ok(await dee.api("POST", `/groups/invites/${i.id ?? i.invite_id}/accept`));
  return g.id;
}

await step("Ada makes the install script for the group's own machine", async () => {
  const name = `workspaces own ${RUN}`;
  await newGroup(name);
  await ada.go("/workspaces");
  await ada.page.getByRole("link", { name: `Set up a workspace for ${name}` }).click();
  await ada.page.getByRole("radio", { name: /already owns/ }).check();
  await btn(ada, "Next").click();
  await btn(ada, "Next").click();
  await text(ada, /Say who looks after the machine/).waitFor();
  await ada.page.getByLabel(/Who looks after/).fill("Ada Live");
  await shot(ada, "machine");
  await btn(ada, "Next").click();
  await btn(ada, "Next").click();
  await btn(ada, "Make my key in this browser").click();
  await ada.page.getByRole("checkbox", { name: /I saved my private key/ }).check();
  await btn(ada, "Next").click();
  await ada.page.getByRole("checkbox", { name: /I may connect this machine/ }).check();
  await btn(ada, "Make the install script").click();
  await text(ada, "Run this script on your machine").waitFor();
  await shot(ada, "script");
  const [file] = await Promise.all([ada.page.waitForEvent("download"), btn(ada, "Save as a file: Install script").click()]);
  const path = await file.path(), script = readFileSync(path, "utf8");
  execFileSync("bash", ["-n", path]);  // the script is only checked for syntax, never run
  token = JSON.parse(/^TOKEN=(.*)$/m.exec(script)[1]);
  await btn(ada, "I saved it, open the workspace").click();
  await ada.page.waitForURL(/[?&]w=/);
  ws = new URL(ada.page.url()).searchParams.get("w");
  await shot(ada, "enrolling");
});
await step("a new script replaces the old one; a used or old token is refused", async () => {
  await btn(ada, "Make a new install script").click();
  const script = await ada.page.getByRole("region", { name: "Run the install script" }).locator("pre").innerText();
  const old = token;
  token = JSON.parse(/^TOKEN=(.*)$/m.exec(script)[1]);
  must((await enrol(old)).status >= 400, "the replaced token still works");
  must((await enrol(token)).status < 300, "the machine could not enrol");
  must((await enrol(token)).status >= 400, "a token works twice");
});
await step("the machine reports in: connected, with its report", async () => {
  const r = await beat({ disk_free_gb: 812, uptime_seconds: 86400, services: { files: true, notebooks: false } });
  must(r.status < 300, `heartbeat: ${r.status} ${await r.text()}`);
  must((await beat({}, seq)).status >= 400, "a repeated heartbeat was accepted");
  await open(dee);
  await text(dee, "Your group's own server is connected and reporting in.").waitFor();
  await shot(dee, "connected");
});
await step("staff see a failed server, without names", async () => {
  if (!sql) return console.log("  (needs AGORA_LIVE_PSQL)");
  sql(`update workspaces_workspaces set state='failed' where id='${ws}'`);
  try {
    await staff.go("/feature-queues");
    await staff.page.getByRole("tab", { name: "Servers" }).click();
    const row = staff.page.locator("li, tr, article").filter({ hasText: ws }).first();
    await row.waitFor();
    must(!(await row.innerText()).includes("workspaces own"), "the group's name is shown to staff");
    await row.scrollIntoViewIfNeeded();
    if (SHOTS) await staff.page.screenshot({ path: `${SHOTS}/wo-staff.png` });
  } finally {
    sql(`update workspaces_workspaces set state='active' where id='${ws}'`);
  }
});
await step("staff wipe a rented server only when nobody is left in its group", async () => {
  if (!sql) return console.log("  (needs AGORA_LIVE_PSQL)");
  const gid = await newGroup(`workspaces left ${RUN}`);
  const key = ok(await ada.api("GET", `/workspaces/${ws}/keys/recipients`)).content.trim().split("\n")[0];
  const rented = ok(await ada.api("POST", `/workspaces/groups/${gid}`, { provider: "fake", region: "ams", plan: "small-1c-2g", template: "mix", admin_keys: [{ user_id: "u_ada", public_key: key }] }));
  await payTest(ok(await ada.api("POST", `/payments/wallets/${rented.wallet_id}/checkout`, { amount_minor: rented.monthly_price_minor, method: "card" })));
  for (let n = 0; n < 2; n += 1) ok(await staff.api("POST", "/workspaces/admin/tick"));
  must((await staff.api("POST", `/workspaces/admin/workspaces/${rented.id}/end`, { reason: "too early" })).status >= 400, "staff could wipe a server of a group with members");
  sql(`update group_members set left_at=now() where group_id='${gid}'`);
  await staff.go("/feature-queues");
  await staff.page.getByRole("tab", { name: "Servers" }).click();
  await btn(staff, `Wipe and end: server ${rented.id}`).click();
  const ask = staff.page.getByRole("dialog");
  await ask.getByRole("textbox").fill("Nobody is left in the group");
  await shot(staff, "wipe");
  await ask.getByRole("button", { name: "Wipe it", exact: true }).click();
  await btn(staff, `Wipe and end: server ${rented.id}`).waitFor({ state: "detached" });
  ok(await staff.api("POST", "/workspaces/admin/tick"));
  must(!JSON.stringify(ok(await staff.api("GET", "/workspaces/admin/attention"))).includes(rented.id), "the wiped server is still listed");
});
await step("disconnecting: the group votes, the machine is left as it is", async () => {
  await open(ada, "danger");
  await btn(ada, "Ask to disconnect").click();
  await ada.page.getByRole("group").getByRole("button", { name: "Yes, ask", exact: true }).click();
  await btn(ada, "Vote yes").click();
  await text(ada, /You voted yes/).waitFor();
  await open(dee, "danger");
  await btn(dee, "Vote yes").click();
  await btn(dee, "Vote yes").waitFor({ state: "detached" });
  await open(dee);
  await text(dee, /^Disconnected/).waitFor();
  await shot(dee, "disconnected");
  must((await beat({})).status >= 400, "a disconnected machine can still report in");
});
await finish();
