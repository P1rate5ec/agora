// Neutral Ground, live: two groups open a room, both bring files, a real program runs on both, both sign, the result is
// downloaded, the room is wiped. Then the refusals: decline, withdraw, a stranger, a plain member.
import { readFile } from "node:fs/promises";
import { API, PHONE, RUN, WEB, fits, start } from "./lib.mjs";

const { member, step, finish } = await start("neutral-ground");
const SHOTS = process.env.AGORA_LIVE_SHOTS;
const shot = (m, name) => (SHOTS ? m.page.screenshot({ path: `${SHOTS}/ng-${name}.png`, fullPage: true }) : null);
const must = (cond, text) => { if (!cond) throw new Error(text); };
const ada = await member("u_ada"), bea = await member("u_bea");
const purpose = `neutral-ground ${RUN}: count the samples we share`;
const btn = (m, name, exact = false) => m.page.getByRole("button", { name, exact });
/** A ConfirmButton: press it, then its yes. */
async function sure(m, label, yes = label) {
  await btn(m, label, true).first().click();
  await m.page.getByRole("group").getByRole("button", { name: yes, exact: true }).click();
}
const csv = (from, n) => `id,value\n${Array.from({ length: n }, (_, i) => `s${from + i},1`).join("\n")}\n`;
async function addFile(m, name, text) {
  await m.page.getByLabel("Add files").setInputFiles({ name, mimeType: "text/csv", buffer: Buffer.from(text) });
  await btn(m, "Add this file to the room").click();
  await btn(m, `Remove ${name}`).waitFor();
}
async function propose(m, what, target = /^Bea reef lab/) {
  await m.go("/neutral-ground");
  await btn(m, "Propose a room").click();
  await m.page.getByRole("radio", { name: target }).check();
  await m.page.getByLabel("What is the room for?").fill(what);
  await shot(m, "propose");
  await btn(m, "Send the proposal").click();
  await m.page.waitForURL(/room=/);
  await btn(m, "Cancel the proposal").waitFor();
  return new URL(m.page.url()).search;
}

let room = "";
await step("Ada proposes a room to Bea's group", async () => {
  room = await propose(ada, purpose);
  await shot(ada, "proposed");
});
await step("Bea finds the proposal in her notifications and accepts", async () => {
  await bea.go("/notifications");
  await shot(bea, "notifications");
  await bea.page.locator(`a[href*="${room.slice(1)}"]`).first().click();
  await bea.page.getByText(purpose).waitFor();
  await shot(bea, "answer");
  await btn(bea, "Accept and open the room").click();
  await bea.page.getByLabel("Add files").waitFor({ timeout: 60000 });
});
await step("both groups bring a file", async () => {
  await addFile(bea, "reef.csv", csv(4, 12));
  await ada.go(`/neutral-ground${room}`);
  await addFile(ada, "soil.csv", csv(0, 12));
  await ada.page.getByText("reef.csv").waitFor();
  await shot(ada, "files");
});
await step("Ada proposes the example program; Bea reads and approves it; it runs", async () => {
  await btn(ada, "Propose a program").click();
  await btn(ada, "Start from an example").click();
  await shot(ada, "program");
  await btn(ada, "Send for approval").click();
  await ada.page.getByText("Your group approved it. Waiting for the other group.").waitFor();
  await bea.go(`/neutral-ground${room}`);
  await shot(bea, "approve");
  await sure(bea, "Approve and run");
  await btn(bea, "Sign", true).waitFor({ timeout: 120000 });
  await shot(bea, "ran");
});
await step("nothing can be downloaded with one signature", async () => {
  await sure(bea, "Sign");
  await btn(bea, "Take back and decline").waitFor();
  must(await btn(bea, /^Download/).count() === 0, "a download is offered after one signature");
});
await step("with both signatures both download the right number", async () => {
  await ada.go(`/neutral-ground${room}`);
  await sure(ada, "Sign");
  for (const m of [ada, bea]) {
    if (m === bea) await bea.go(`/neutral-ground${room}`);
    const [file] = await Promise.all([m.page.waitForEvent("download"), btn(m, /^Download/).click()]);
    const text = await readFile(await file.path(), "utf8");
    must(text.trim() === "In both files: 8", `the result says ${text}`);
  }
  await shot(ada, "signed");
});
await step("a program that fails says so and keeps nothing", async () => {
  await btn(ada, "Propose a program").click();
  await ada.page.getByLabel("What does it do?").fill("Stops with an error");
  await ada.page.getByLabel("The program (Python)").fill("raise SystemExit(3)");
  await btn(ada, "Send for approval").click();
  await ada.page.getByText("Your group approved it. Waiting for the other group.").waitFor();
  await bea.go(`/neutral-ground${room}`);
  await sure(bea, "Approve and run");
  await bea.page.locator("li", { hasText: "Stops with an error" }).getByText("Stopped with an error", { exact: true }).waitFor({ timeout: 90000 });
  await shot(bea, "failed-run");
});
await step("a changed file makes an open program out of date", async () => {
  await btn(bea, "Propose a program").click();
  await btn(bea, "Start from an example").click();
  await btn(bea, "Send for approval").click();
  await bea.page.getByText("Your group approved it. Waiting for the other group.").waitFor();
  await ada.go(`/neutral-ground${room}`);
  await addFile(ada, "extra.csv", csv(100, 6));
  await ada.page.getByText(/^Declined and out of date/).click();
  await ada.page.getByText("Out of date", { exact: true }).waitFor();
});
await step("the screens fit a phone", async () => {
  const phone = await member("u_bea", PHONE);
  await phone.go("/neutral-ground");
  await fits(phone.page);
  await shot(phone, "phone-list");
  await phone.go(`/neutral-ground${room}`);
  await btn(phone, "Propose a program").waitFor();
  await fits(phone.page);
  await shot(phone, "phone-room");
});
await step("a stranger cannot open the room; a plain member can look but not decide", async () => {
  const cy = await member("u_cy"), dee = await member("u_dee");
  cy.expected.push(/404 GET \/v1\/neutralground\/sessions\//);
  await cy.go(`/neutral-ground${room}`);
  await cy.page.getByText("This room is not open to you").waitFor();
  await dee.go(`/neutral-ground${room}`);
  await dee.page.getByText("Only an admin can wipe it.").waitFor();
  must(await btn(dee, "Propose a program").count() === 0, "a plain member may propose a program");
  await shot(dee, "member");
});
await step("Bea wipes the room; Ada is told and the file is gone", async () => {
  await sure(bea, "Wipe now", "Wipe it");
  await bea.page.getByText(/^Wiped/).first().waitFor();
  await shot(bea, "wiped");
  const list = await ada.api("GET", `/neutralground/sessions/${new URLSearchParams(room).get("room")}`);
  must(list.body.status === "wiped" && list.body.exports.every((e) => !e.downloadable), "still downloadable after the wipe");
  await ada.go("/notifications");
  await ada.page.locator(`a[href*="${room.slice(1)}"]`).first().click();
  await ada.page.getByText(/^Wiped/).first().waitFor();
});
await step("decline and withdraw", async () => {
  const second = await propose(ada, `neutral-ground ${RUN}: to decline`);
  await bea.go(`/neutral-ground${second}`);
  await sure(bea, "Decline");
  await bea.page.getByText("Cancelled", { exact: true }).waitFor();
  await shot(bea, "declined");
  await propose(ada, `neutral-ground ${RUN}: to withdraw`);
  await sure(ada, "Cancel the proposal", "Yes, cancel it");
  await btn(ada, "Cancel the proposal").waitFor({ state: "detached" });
  await shot(ada, "withdrawn");
});
await step("a person can be invited and picks the group", async () => {
  await ada.go("/neutral-ground");
  await btn(ada, "Propose a room").click();
  await ada.page.getByRole("radio", { name: "A person I know" }).click();
  await ada.page.getByRole("combobox", { name: "The person" }).click();
  await ada.page.getByRole("option", { name: "Eli Live" }).click();
  await ada.page.getByLabel("What is the room for?").fill(`neutral-ground ${RUN}: by person`);
  await btn(ada, "Send the proposal").click();
  await ada.page.waitForURL(/room=/);
  const eli = await member("u_eli");
  await eli.go(`/neutral-ground${new URL(ada.page.url()).search}`);
  await eli.page.getByRole("combobox", { name: "Which of your groups takes part?" }).click();
  await eli.page.getByRole("option", { name: "Eli soil lab" }).click();
  await shot(eli, "person");
  await btn(eli, "Accept and open the room").click();
  await eli.page.getByLabel("Add files").waitFor({ timeout: 60000 });
  await sure(eli, "Wipe now", "Wipe it");
  await eli.page.getByText(/^Wiped/).first().waitFor();
});
await finish();
