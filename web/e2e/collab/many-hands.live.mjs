// Live walk of Many Hands through the real screens and API: propose, freeze, invite, three labs sign, typed rows and a
// CSV, sealed data, release, pooled numbers, authorship, draft paper; then a lab dropping out and a cancelled study.
// Needs AGORA_LIVE_WEB_URL / AGORA_LIVE_API_URL; u_ada (g_ada), u_bea, u_cy, u_eli with their lab groups.
import { RUN, PHONE, start, fits, isOn } from "./lib.mjs";

const { member, step, finish } = await start("many-hands");
const [ada, bea, cy, eli] = [await member("u_ada"), await member("u_bea"), await member("u_cy"), await member("u_eli", PHONE)];
const title = `many-hands-walk ${RUN}`;
const due = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
let url = "", id = "";

const see = (m, text) => m.page.getByText(text).first().waitFor();
const click = (scope, name) => scope.getByRole("button", { name, exact: typeof name === "string" }).first().click();
async function pick(m, scope, label, option) {
  await scope.getByRole("combobox", { name: label }).click();
  await m.page.getByRole("option", { name: option, exact: true }).click();
}

async function propose(name, { places = 3, group = "Ada soil lab", ethics = false } = {}) {
  const p = ada.page;
  await ada.go("/many-hands");
  await p.getByRole("tab", { name: "New study" }).click();
  await p.getByLabel("Title").fill(name);
  await p.getByLabel("Summary").fill("Soil temperature across labs.");
  await p.getByLabel("Exact protocol").fill("Measure at 10 cm depth at noon, five minutes after inserting the probe.");
  const fields = [["temp_c", "Number"], ["cores", "Whole number"], ["site_note", "Text"], ["shaded", "Yes or no"], ["soil", "One of a list"]];
  for (const [i, [field, type]] of fields.entries()) {
    if (i) await click(p, "Add a field");
    const box = p.getByRole("group", { name: `Field ${i + 1}`, exact: true });
    await box.getByLabel("Name").fill(field);
    await pick(ada, box, "Type", type);
    if (field === "temp_c") {
      await box.getByLabel("Lowest (optional)").fill("-10");
      await box.getByLabel("Highest (optional)").fill("80");
    }
    if (field === "soil") await box.getByLabel("Choices, one per line").fill("sand\nclay\nloam");
  }
  await p.getByLabel("Lab places").fill(String(places));
  await p.getByLabel("Data due (end of day, UTC)").fill(due);
  if (ethics) await p.getByRole("checkbox", { name: /ethics approval/ }).check();
  if (group) await pick(ada, p, "Your group (optional)", group);
  await click(p, "Save draft");
  await p.waitForURL(/many-hands\/[^/]+$/);
  url = new URL(p.url()).pathname;
  id = url.split("/").pop();
  await see(ada, /Only you can see this draft/);
  await click(p, "Freeze and open to labs");
  await click(p, "Yes, freeze it");
  await see(ada, "Frozen. Labs can sign up now.");
}

async function sign(m, lab, ethics = "Approved or exempt") {
  const p = m.page;
  await m.go(url);
  const form = p.getByRole("form", { name: "Sign up your lab" });
  await pick(m, form, "Your lab (one of your groups)", lab);
  await pick(m, form, "Your lab's ethics approval", ethics);
  if (ethics === "Approved or exempt") await form.getByLabel("Approval or exemption reference").fill("REB-1234");
  await form.getByLabel("Sign with your name").fill(`${m.id.slice(2)} signer`);
  await form.getByRole("checkbox").check();
  await click(form, "Sign the terms");
  await p.getByRole("region", { name: "Your lab", exact: true }).waitFor();
}

const ROWS = {
  u_bea: [["10", "1", "a", "yes", "sand"], ["20", "2", "b", "no", "clay"]],
  u_cy: [["30", "3", "c", "yes", "sand"], ["40", "4", "d, with comma", "yes", "loam"], ["50", "5", "e", "no", "sand"]],
  u_eli: [["60", "6", "f", "yes", "clay"]],
};
async function typeRows(m, rows) {
  const p = m.page;
  for (const [i, r] of rows.entries()) {
    if (i) await click(p, "Add a row");
    const box = p.getByRole("group", { name: `Row ${i + 1}`, exact: true });
    await box.getByLabel("temp_c").fill(r[0]);
    await box.getByLabel("cores").fill(r[1]);
    await box.getByLabel("site_note").fill(r[2]);
    await pick(m, box, "shaded", r[3]);
    await pick(m, box, "soil", r[4]);
  }
}
async function seal(m) {
  const fields = await m.page.getByRole("group", { name: "Row 1", exact: true }).locator("label").allInnerTexts();
  if (fields.join(" ").toLowerCase() !== "temp_c cores site_note shaded soil") throw new Error(`fields out of order: ${fields}`);
  await m.page.getByRole("checkbox", { name: "We followed the protocol exactly" }).check();
  for (let n = 0; ; n += 1) {  // walks sharing these members can run into the per-member rate limit: wait, try again
    await click(m.page, "Seal and submit");
    await click(m.page, "Yes, seal it");
    const sealed = m.page.getByText("Your lab's data is sealed.");
    await sealed.or(m.page.getByText("too many requests")).first().waitFor();
    if (await sealed.count()) return;
    if (n === 3) throw new Error("still too many requests");
    await m.page.waitForTimeout(20000);
  }
}
/** Nobody but a lab's own signer can read rows before release. */
async function sealedFrom(m) {
  m.expected.push(/^(403|404|409) GET \/v1\/manyhands\/studies\/[^/]+\/(results|submissions\/mine)/);
  const results = await m.api("GET", `/manyhands/studies/${id}/results`);
  if (results.status < 400) throw new Error(`${m.id} read results early: ${JSON.stringify(results.body).slice(0, 200)}`);
  const sub = await m.api("GET", `/manyhands/studies/${id}/submissions/mine`);
  if (JSON.stringify(sub.body).includes("d, with comma") && m.id !== "u_cy") throw new Error(`${m.id} read another lab's rows`);
}

await step("propose a study with five field types and freeze it", () => propose(title, { ethics: true }));
await step("invite labs by search", async () => {
  const form = ada.page.getByRole("form", { name: "Invite labs" });
  await form.getByLabel("Who to look for (optional)").fill("soil");
  await click(form, "Find and invite");
  await form.getByRole("status").waitFor();
  console.log("     " + (await form.getByRole("status").innerText()).replace(/\n/g, "; ").slice(0, 200));
});
await step("an invited or visiting lab finds it in the list", async () => {
  await bea.go("/many-hands");
  await bea.page.getByRole("link", { name: title }).first().click();
  await see(bea, "Authorship terms");
});
await step("three labs sign (one confirms ethics afterwards)", async () => {
  await sign(bea, "Bea reef lab");
  await sign(cy, "Cy soil lab", "Not confirmed yet");
  await see(cy, "Confirm your ethics approval above to unlock data entry.");
  const form = cy.page.getByRole("form", { name: "Ethics confirmation" });
  await pick(cy, form, "Your lab's ethics approval", "Approved or exempt");
  await form.getByLabel("Approval or exemption reference").fill("REB-77");
  await click(form, "Save confirmation");
  await see(cy, "Your lab's data");
  await sign(eli, "Eli soil lab");
  await fits(eli.page);
});
await step("a signed lab's notification to the proposer opens the study", async () => {
  await ada.go("/notifications");
  await ada.page.locator(".notif-row", { hasText: title }).filter({ hasText: "A lab signed" }).first().getByRole("link").click();
  await ada.page.waitForURL(new RegExp(url));
});
await step("lab 1 types its rows, seals them", async () => {
  await bea.go(url);
  await typeRows(bea, ROWS.u_bea);
  await click(bea.page, "Check the rows");
  await see(bea, "All 2 rows pass the checks.");
  await seal(bea);
});
await step("lab 2 loads a CSV with errors, is told what, corrects it", async () => {
  await cy.go(url);
  const p = cy.page;
  await p.getByText("Paste or upload CSV").click();
  const box = p.getByLabel("CSV, with the field names on the first line");
  await box.fill("temp_c,cores,site_note,shaded,soil\n999,3.5,c,maybe,mud\n40,4,x,yes,loam");
  await click(p, "Load rows");
  await see(cy, "Fix these 4 problems first:");
  await click(p, "Seal and submit");
  await click(p, "Yes, seal it");
  await see(cy, /Either tick that you followed the protocol/);
  const quote = (v) => (v.includes(",") ? `"${v}"` : v);
  await box.fill(["temp_c,cores,site_note,shaded,soil", ...ROWS.u_cy.map((r) => r.map(quote).join(","))].join("\n"));
  await click(p, "Load rows");
  await see(cy, "Loaded 3 rows from CSV.");
  await seal(cy);
});
await step("nobody can read rows early (proposer, other lab, outsider)", async () => {
  await ada.go(url);
  await see(ada, "You cannot see any data before release.");
  if (await ada.page.getByRole("button", { name: "Release results" }).count()) throw new Error("release offered with a lab missing");
  for (const m of [ada, bea, eli]) await sealedFrom(m);
  const main = await ada.page.locator("main").innerText();
  if (main.includes("with comma")) throw new Error("rows on the proposer's screen");
});
await step("lab 3 sends from a phone; everyone in, so the proposer can release", async () => {
  await eli.go(url);
  await typeRows(eli, ROWS.u_eli);
  await fits(eli.page);
  await eli.page.screenshot({ path: "/tmp/shots/walk/mh-phone-entry.png", fullPage: true });
  await seal(eli);
  await ada.go(url);
  await see(ada, "All conditions are met.");
  await click(ada.page, "Release results");
  await click(ada.page, "Release");
  await see(ada, "Results are released.");
});
await step("pooled numbers match the hand calculation; authors in the agreed order", async () => {
  const table = async (name) => (await ada.page.getByRole("region", { name }).innerText()).replace(/\s+/g, " ");
  await ada.page.getByRole("region", { name: "Pooled table" }).waitFor();
  const pooled = await table("Pooled table");
  // temp_c 10..60 and cores 1..6; lab means temp 15, 40, 60 and cores 1.5, 4, 6
  for (const want of ["temp_c 6 mean 35, SD 18.7083, from 10 to 60; mean of lab means 38.3333",
    "cores 6 mean 3.5, SD 1.87083, from 1 to 6; mean of lab means 3.83333", "yes: 4", "no: 2", "sand: 3", "clay: 2", "loam: 1"]) {
    if (!pooled.includes(want)) throw new Error(`missing "${want}" in ${pooled}`);
  }
  const perLab = await table("Results by lab");
  for (const want of ["Lab Rows Mean temp_c Mean cores Bea reef lab 2 15 1.5 Cy soil lab 3 40 4 Eli soil lab 1 60 6"]) {
    if (!perLab.includes(want)) throw new Error(`missing "${want}" in ${perLab}`);
  }
  const authors = await ada.page.getByRole("region", { name: "Pooled results" }).locator("ol li").allInnerTexts();
  const want = ["Bea Live (Bea reef lab)", "Cy Live (Cy soil lab)", "Eli Live (Eli soil lab)", "Ada Live (proposer)"];
  if (authors.join("|") !== want.join("|")) throw new Error(`authors ${authors}`);
  await ada.page.screenshot({ path: "/tmp/shots/walk/mh-results.png", fullPage: true });
});
if (isOn("publishing")) await step("publishing hand-off shows the draft paper", async () => {
  const problems = ada.page.getByText("Some follow-ups did not work:");
  if (await problems.count()) console.log("     " + (await problems.locator("xpath=..").locator("xpath=..").innerText()).replace(/\n/g, " "));
  await ada.page.getByRole("link", { name: "Open Publishing" }).click();
  await ada.page.waitForURL(/publishing/);
  await pick(ada, ada.page.locator("main"), "Group", "Ada soil lab");
  await ada.page.locator("main").getByText(title).filter({ visible: true }).first().waitFor();
});
await step("a lab sees the results from its release notification", async () => {
  await eli.go("/notifications");
  await eli.page.locator(".notif-row", { hasText: title }).filter({ hasText: "released" }).first().getByRole("link").click();
  await eli.page.getByRole("region", { name: "Pooled table" }).waitFor();
  await fits(eli.page);
  await eli.page.screenshot({ path: "/tmp/shots/walk/mh-phone-results.png", fullPage: true });
});

await step("a lab drops out; the proposer sees why and the study carries on", async () => {
  await propose(`many-hands-drop ${RUN}`, { places: 2, group: null });
  await sign(bea, "Bea reef lab", "Not needed");
  await click(bea.page, "Withdraw our lab");
  await bea.page.getByRole("textbox", { name: /Why\?/ }).fill("Our probe broke.");
  await click(bea.page, "Withdraw");
  await see(bea, "Bea reef lab withdrew from this study.");
  await ada.go(url);
  await see(ada, /reason: Our probe broke/);
  await sign(cy, "Cy soil lab", "Not needed");
});
await step("cancel a study: labs are told, nothing is pooled, outsiders no longer see it", async () => {
  await ada.go(url);
  await click(ada.page, "Cancel study");
  await ada.page.getByRole("textbox", { name: /Why\?/ }).fill("Funding ended.");
  await click(ada.page, "Cancel the study");
  await see(ada, /This study was cancelled: Funding ended/);
  await cy.go("/notifications");
  await cy.page.locator(".notif-row", { hasText: `many-hands-drop ${RUN}` }).filter({ hasText: "cancelled" }).first().getByRole("link").click();
  await see(cy, /This study was cancelled: Funding ended/);
  eli.expected.push(/^404 GET \/v1\/manyhands\/studies\//);
  await eli.go(url);
  await see(eli, /not found/i);
});
await finish();
