// If We Vanish, walked by five members on the real API: a split-key deposit that is really released and opened, a
// check-in that stops a release, and a cancellation. Time jumps need AGORA_DATABASE_URL (jump.py). Vault key backups are
// kept in AGORA_LIVE_KEYS (default: a folder in the temp directory) so that the walk can run again on the same server.
import { createHash, randomBytes } from "node:crypto";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { fits, PHONE, pick, RUN, start } from "./lib.mjs";

const { member, step, finish } = await start("if-we-vanish");
const here = fileURLToPath(new URL(".", import.meta.url));
const services = join(here, "../../../services");
const jump = (id, days) => JSON.parse(execFileSync(process.env.AGORA_LIVE_PYTHON ?? join(services, ".venv/bin/python"), [join(here, "jump.py"), "deposit", id, String(days)],
  { env: { ...process.env, PYTHONPATH: services }, encoding: "utf8" }).trim().split("\n").at(-1));
const keyDir = process.env.AGORA_LIVE_KEYS ?? join(tmpdir(), "agora-live-keys");
mkdirSync(keyDir, { recursive: true });
const PASS = "a long walk by the river";
const material = join(tmpdir(), `if-we-vanish-${RUN}.bin`);
writeFileSync(material, randomBytes(150_000));
const sha = (f) => createHash("sha256").update(readFileSync(f)).digest("hex");
const must = (ok, why) => { if (!ok) throw new Error(why); };
const shot = (m, name) => process.env.AGORA_LIVE_SHOTS && m.page.screenshot({ path: join(process.env.AGORA_LIVE_SHOTS, `iwv-${name}.png`), fullPage: true });

const ada = await member("u_ada"), bea = await member("u_bea"), cy = await member("u_cy"), eli = await member("u_eli"), dee = await member("u_dee");
for (const m of [bea, cy, eli, dee, ada]) m.expected.push(/^404 GET \/v1\/vault\/keys\//);  // "no vault key yet"
const agents = [bea, cy, eli];
const page = (id) => `/if-we-vanish?deposit=${id}`;

/** Set up a vault key on the screen the member is on, or restore the one an earlier run made. */
async function vaultKey(m) {
  const file = join(keyDir, `${m.id}.json`), p = m.page;
  if (existsSync(file)) {
    await p.getByText("Restore from a key backup file").click();
    await p.getByLabel("Key backup (.json)").setInputFiles(file);
    await p.getByRole("form", { name: "Restore vault key" }).getByLabel("Passphrase").fill(PASS);
    await p.getByRole("button", { name: "Restore" }).click();
  } else {
    await p.getByLabel("Passphrase (8+ characters)").fill(PASS);
    await p.getByLabel("Repeat passphrase").fill(PASS);
    await p.getByRole("button", { name: "Generate key" }).click();
    const [d] = await Promise.all([p.waitForEvent("download"), p.getByRole("button", { name: "Download key backup" }).click()]);
    await d.saveAs(file);
  }
  await p.getByRole("heading", { name: "Your vault key is unlocked" }).waitFor();
}
async function unlock(m) {
  await m.page.getByRole("form", { name: "Unlock vault" }).getByLabel("Passphrase").fill(PASS);
  await m.page.getByRole("button", { name: "Unlock" }).click();
}
/** The four set-up steps, as far as the review. */
async function deposit(m, { title, group, file, text, recipient, names, split }) {
  const p = m.page;
  await m.go("/if-we-vanish");
  await p.getByRole("button", { name: "New deposit" }).click();
  await p.getByLabel("Title").fill(title);
  if (group) await pick(p, "Whose deposit is it?", group);
  if (file) await p.getByLabel("File", { exact: true }).setInputFiles(file);
  else {
    await p.getByText("Written instructions").click();
    await p.getByLabel("Instructions", { exact: true }).fill(text);
    await p.getByRole("button", { name: "Encrypt these instructions" }).click();
  }
  await p.getByText(/^Encrypted on this device/).waitFor();
  await p.getByRole("button", { name: "Next", exact: true }).click();
  await pick(p, "Person", recipient);
  await p.getByRole("button", { name: "Next", exact: true }).click();
  for (const n of names) await p.getByRole("checkbox", { name: n }).check();
  if (!split) await p.getByRole("radio", { name: /Agora holds the key/ }).check();
  await p.getByRole("button", { name: "Next", exact: true }).click();
  await p.getByRole("heading", { name: "Check before you send" }).waitFor();
  await shot(m, `review-${split ? "split" : "server"}`);
  await p.getByRole("button", { name: "Make the deposit" }).click();
  await p.waitForURL(/deposit=/);
  await p.getByRole("button", { name: /still here$/ }).waitFor();
  return new URL(p.url()).searchParams.get("deposit");
}
const NAMES = ["Bea Live", "Cy Live", "Eli Live"];
const title = `if-we-vanish split ${RUN}`;
let split = "", group = "";

await step("three agents and the recipient set up a vault key in their own browser", async () => {
  for (const m of [...agents, dee]) { await m.go("/vault"); await vaultKey(m); }
});
await step("the depositor makes a split-key deposit of a file", async () => {
  split = await deposit(ada, { title, file: material, recipient: "Dee Live", names: NAMES, split: true });
  await shot(ada, "deposit");
  const d = (await ada.api("GET", `/ifwevanish/deposits/${split}`)).body;
  must(d.mode === "threshold" && d.k === 2 && d.agents.length === 3 && d.has_copy, JSON.stringify(d).slice(0, 300));
});
await step("the agents find it in their notifications and accept", async () => {
  for (const m of agents) {
    await m.go("/notifications");
    await m.page.locator(`a[href*="${split}"]`).first().click();
    await m.page.waitForURL(new RegExp(split));
    await m.page.getByText("Your code:").waitFor();
    await m.page.getByRole("button", { name: "I accept" }).click();
    await m.page.getByText(/^You accepted\. We tell you/).waitFor();
  }
  await shot(bea, "agent-accepted");
});
await step("nobody can open it early, and a stranger to it sees nothing", async () => {
  must(split, "there is no deposit to try");
  must((await dee.api("GET", `/ifwevanish/deposits/${split}/key`)).status >= 400, "the recipient got a key before the release");
  must(!("envelope" in ((await bea.api("GET", `/ifwevanish/deposits/${split}/my-share`)).body ?? {})), "an agent got the piece early");
});
await step("29 days: only reminders; day 30 and on: the release process starts", async () => {
  must(jump(split, 29).at(-1).state === "active", "moved too early");
  await ada.go("/notifications");
  await ada.page.locator(`a[href*="${split}"]`).first().click();
  await ada.page.getByText(/by tomorrow|today/).first().waitFor();
  await shot(ada, "due");
  must(jump(split, 2).at(-1).state === "release_pending", "did not start");
  await ada.go(page(split));
  await ada.page.getByText("This stops the release process at once.").waitFor();
  await shot(ada, "pending");
});
await step("after the waiting period the agents are asked", async () => {
  must(jump(split, 12).at(-1).state === "release_pending", "the waiting period was cut short");
  const end = jump(split, 2);
  must(end.at(-1).state === "releasable", JSON.stringify(end));
});
await step("an agent with a wrong code cannot pass the piece on; two with the right code can", async () => {
  await dee.go(page(split));
  const code = (await dee.page.getByRole("group", { name: "Your vault key" }).locator("code").first().innerText()).trim();
  await shot(dee, "recipient-code");
  for (const m of [bea, cy]) {
    await m.go("/notifications");
    await m.page.locator(`a[href*="${split}"]`).first().click();
    await unlock(m);
    const box = m.page.getByLabel("Code from Dee Live");
    if (m === bea) {
      await box.fill("0000 0001");
      await m.page.getByRole("button", { name: "Agree and pass my key piece on" }).click();
      await m.page.getByText(/does not match/).waitFor();
    }
    await box.fill(code);
    await shot(m, `agent-codes-${m.id}`);
    await m.page.getByRole("button", { name: "Agree and pass my key piece on" }).click();
    await m.page.getByText(m === bea ? /You agreed to the release/ : /The release agents agreed on/).waitFor();
    if (m === bea) await shot(m, "agent-agreed");
  }
});
await step("the recipient opens it and gets the exact original file", async () => {
  await dee.go("/notifications");
  await dee.page.locator(`a[href*="${split}"]`).first().click();
  await unlock(dee);
  const [d] = await Promise.all([dee.page.waitForEvent("download"), dee.page.getByRole("button", { name: "Open and download" }).click()]);
  must(d.suggestedFilename() === `if-we-vanish-${RUN}.bin`, d.suggestedFilename());
  must(sha(await d.path()) === sha(material), "the file differs from the original");
  await dee.page.getByText(/^Opened and checked/).waitFor();
  await shot(dee, "opened");
  eli.expected.push(/^409 /);
  await eli.go(page(split));
  must(!(await eli.page.getByRole("button", { name: /pass my key piece on/ }).count()), "a late agent can still act");
  await eli.page.getByText(/Nothing is left for you to do/).waitFor();
  await shot(eli, "late-agent");
});
await step("a group deposit: a plain member's check-in stops the release", async () => {
  group = await deposit(ada, { title: `if-we-vanish group ${RUN}`, group: "Ada soil lab", text: "Run make all.\nThen read NOTES.", recipient: "Bea Live", names: NAMES, split: false });
  await eli.go(page(group));
  await eli.page.getByRole("button", { name: /Report that .* is gone/ }).click();
  await eli.page.getByLabel("What you know").fill("Their site is down and nobody answers.");
  await eli.page.getByRole("button", { name: "Start the release process" }).click();
  await eli.page.getByText("Release process started", { exact: true }).waitFor();
  await dee.go("/notifications");
  await dee.page.locator(`a[href*="${group}"]`).first().click();
  await dee.page.getByText("This stops the release process at once.").waitFor();
  await shot(dee, "group-pending");
  await dee.page.getByRole("button", { name: "We are still here" }).click();
  await dee.page.getByText("Closed and watched").waitFor();
  must((await bea.api("GET", `/ifwevanish/deposits/${group}/key`)).status >= 400, "the recipient got a key");
});
await step("cancel, keep, cancel again; after 7 days it is gone", async () => {
  const p = ada.page;
  const cancel = async () => {
    await p.getByRole("button", { name: "Cancel deposit" }).click();
    await p.getByRole("button", { name: "Cancel this deposit" }).click();
    await p.getByRole("button", { name: "Yes, cancel it" }).click();
    await p.getByText(/will be cancelled and its key destroyed/).waitFor();
  };
  await ada.go(page(group));
  await shot(ada, "manage");
  await cancel();
  await p.getByRole("button", { name: "Keep the deposit" }).click();
  await p.getByText(/will be cancelled and its key destroyed/).waitFor({ state: "detached" });
  await cancel();
  must(jump(group, 6).at(-1).state === "active", "cancelled too early");
  must(jump(group, 2).at(-1).state === "cancelled", "not cancelled");
  await ada.go(page(group));
  await p.getByText("Nothing can be released any more.", { exact: false }).waitFor();
  await shot(ada, "cancelled");
});
await step("the main screens fit a phone", async () => {
  const phone = await member("u_ada", PHONE);
  for (const path of ["/if-we-vanish", page(split), page(group)]) { await phone.go(path); await fits(phone.page); await shot(phone, `phone-${path.length}`); }
  await phone.go("/if-we-vanish");
  await phone.page.getByRole("button", { name: "New deposit" }).click();
  await fits(phone.page);
  await shot(phone, "phone-new");
});
await finish();
