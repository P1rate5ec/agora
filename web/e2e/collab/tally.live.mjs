// "Has Anyone Tried This?" live walk: u_ada asks, three groups answer differently, the tally appears only after K
// answers and the daily release, then notes and the AI draft, change-and-ask-again, opt-out, end and delete.
// The clock is moved with the worker job itself (AGORA_DATABASE_URL and the service settings; AGORA_LIVE_PYTHON).
// g_bea, g_cy and g_eli must be a week old. A member may ask 5 questions a day: for a third run in one day set
// AGORA_LIVE_TALLY_ASKER=u_dee. See lib.mjs for env.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { PHONE, RUN, fits, start } from "./lib.mjs";

const { member, step, finish } = await start("tally");
if (!process.env.AGORA_DATABASE_URL) {
  console.log("SKIP: set AGORA_DATABASE_URL (the walk runs the worker job to let days pass)");
  process.exit(0);
}
const services = fileURLToPath(new URL("../../../services", import.meta.url));
const TICK = `import sys
from datetime import timedelta
from agora.core import db
from agora.core.ids import utcnow
from agora.main import load_modules
load_modules()
from agora.modules.tally import api
with db.session_factory()() as s:
    api.tick(s, utcnow() + timedelta(hours=int(sys.argv[1]))); s.commit()`;
const tick = (hours) => execFileSync(process.env.AGORA_LIVE_PYTHON ?? `${services}/.venv/bin/python`, ["-c", TICK, String(hours)], { cwd: services, stdio: "pipe" });
const SHOTS = process.env.AGORA_LIVE_WEB_SHOTS;
const shot = async (m, label) => { if (SHOTS) await m.page.screenshot({ path: `${SHOTS}/ta-${label}.png`, fullPage: true }); };
const check = (ok, why) => { if (!ok) throw new Error(why); };

const ada = await member(process.env.AGORA_LIVE_TALLY_ASKER ?? "u_ada");
const bea = await member("u_bea");
const cy = await member("u_cy", PHONE);
const eli = await member("u_eli");
const labs = [[bea, "g_bea"], [cy, "g_cy"], [eli, "g_eli"]];
const topic = `zq${RUN}`;
const Q1 = `Has anyone tried ${topic} cryosectioning of frozen kelp blades at four degrees overnight?`;
const Q2 = `Has anyone tried ${topic} cryosectioning of frozen kelp blades with a sucrose soak first?`;
const NOTE_BEA = `tally ${RUN}: overnight at four degrees held the sections together.`;
const NOTE_CY = `tally ${RUN}: the sections fell apart on the slide every time.`;

const view = (m, tabName, group) => m.go(`/has-anyone-tried?view=${tabName}${group ? `&group=${group}` : ""}`);
const question = (m, t) => m.page.getByRole("list", { name: "My questions" }).getByRole("listitem").filter({ hasText: t }).first();
const arrived = (m, t) => m.page.locator("main li.card").filter({ hasText: t }).first();

async function settings(m, gid, on) {
  await view(m, "group", gid);
  const form = m.page.getByRole("form", { name: "Group settings" });
  const gets = form.getByRole("switch", { name: /Our group gets questions/ });
  await gets.waitFor();
  if ((await gets.isChecked()) !== on) await gets.click();
  for (const b of await form.getByRole("button", { name: /^Remove / }).all()) await b.click();
  await form.getByLabel("Topics we can answer").fill(`${topic} cryosectioning kelp blades frozen`);
  await form.getByLabel("Topics we can answer").press("Enter");
  const only = form.getByRole("switch", { name: /Match on these topics only/ });
  if (!(await only.isChecked())) await only.click();
  await form.getByRole("button", { name: "Save settings" }).click();
  await m.page.getByText("Settings saved").first().waitFor();
}

await step("each group admin turns questions on and names topics", async () => {
  for (const [m, gid] of labs) await settings(m, gid, true);
});
await step("a question that seems to name a lab is asked to be reworded", async () => {
  await view(ada, "ask");
  const form = ada.page.getByRole("form", { name: "Ask a question" });
  await form.getByLabel("Your question").fill("Has anyone repeated what the Smith lab reported in Smith et al. 2020?");
  await form.getByRole("button", { name: "Send question" }).click();
  await ada.page.getByRole("button", { name: "Change the wording" }).click();
});
await step("u_ada asks; it waits and says nothing about which groups", async () => {
  const form = ada.page.getByRole("form", { name: "Ask a question" });
  await form.getByLabel("Your question").fill(Q1);
  await form.getByRole("button", { name: "Send question" }).click();
  await question(ada, Q1).getByText("Waiting for answers").waitFor();
  tick(0);
});
await step("the group admin's notification opens the inbox", async () => {
  await bea.go("/notifications");
  const note = bea.page.getByRole("link", { name: /Has anyone in your group tried this/ }).first();
  if (!(await note.count())) return console.log("  note: no new notice (at most one a day per person)");
  await note.click();
  await bea.page.waitForURL(/has-anyone-tried\?view=answer/);
  await view(bea, "answer", "g_bea");
  await arrived(bea, Q1).waitFor();
});
await step("each group sees the question, without the asker", async () => {
  for (const [m, gid] of labs) {
    await view(m, "answer", gid);
    await arrived(m, Q1).waitFor();
    check(!(await m.page.locator("main").innerText()).includes("Ada Live"), "the asker is named");
  }
  await fits(cy.page);
  await shot(cy, "1-inbox-phone");
});
await step("AI draft: off by the group's setting it says so; on with no usable AI it says why", async () => {
  await view(bea, "answer", "g_bea");
  await arrived(bea, Q1).getByText(/No AI help here/).waitFor();
  check((await bea.api("PUT", "/groups/g_bea/ai-policy", { ai_policy: "read" })).status === 200, "could not let AI read");
  try {
    await view(bea, "answer", "g_bea");
    await arrived(bea, Q1).getByRole("button", { name: /Look in our notes with AI/ }).click();
    await arrived(bea, Q1).getByText(/^No draft:|Draft from your group/).first().waitFor();
    await view(bea, "group", "g_bea");
    const form = bea.page.getByRole("form", { name: "Add a note" });
    await form.getByRole("textbox").fill(`tally ${RUN}: we soaked kelp blades overnight before cryosectioning.`);
    await form.getByRole("checkbox").check();
    await form.getByRole("button", { name: "Save note" }).click();
    await bea.page.getByRole("list", { name: "Notes" }).getByText(`tally ${RUN}: we soaked`).waitFor();
    await view(bea, "answer", "g_bea");
    const item = arrived(bea, Q1);
    await item.getByRole("button", { name: /Look in our notes with AI/ }).click();
    await item.getByText(/^No draft:|Draft from your group/).first().waitFor();
    console.log(`  note: AI draft said: ${(await item.locator('[role="status"]').first().innerText()) || "a draft"}`);
    await shot(bea, "2-draft");
  } finally {
    await bea.api("PUT", "/groups/g_bea/ai-policy", { ai_policy: "humans_only" });
    for (const n of (await bea.api("GET", "/tally/groups/g_bea/notes")).body) if (n.text.includes(`tally ${RUN}`)) await bea.api("DELETE", `/tally/notes/${n.id}`);
  }
});

async function answer(m, gid, outcome, note) {
  await view(m, "answer", gid);
  const item = arrived(m, Q1);
  await item.getByRole("button", { name: /^Answer( after all)?$/ }).click();
  const form = item.getByRole("form", { name: "Answer for the group" });
  await form.getByRole("radio", { name: "Yes, we tried it" }).check();
  await form.getByRole("radio", { name: outcome }).check();
  await form.getByLabel(/Note/).fill(note);
  await form.getByRole("button", { name: "Send answer" }).click();
  await item.getByText("Your group answered").waitFor();
}
async function noTally(hours) {
  tick(hours);
  await view(ada, "mine");
  await question(ada, Q1).getByText("Waiting for answers").waitFor();
  check(!(await question(ada, Q1).getByText("Groups that answered").count()), "a tally shows too early");
}

await step("two answers that differ: no tally, even a day later", async () => {
  await answer(bea, "g_bea", "It worked", NOTE_BEA);
  await answer(cy, "g_cy", "We could not reproduce it", NOTE_CY);
  await noTally(36);
});
await step("the third group stays silent, then is only counted", async () => {
  await view(eli, "answer", "g_eli");
  await arrived(eli, Q1).getByRole("button", { name: "Stay silent" }).click();
  await arrived(eli, Q1).getByText("Your group stays silent").waitFor();
  await noTally(60);
  await view(eli, "answer", "g_eli");
  await arrived(eli, Q1).getByRole("button", { name: "Just count us" }).click();
  await eli.page.getByRole("button", { name: "Yes, count us" }).click();
  await arrived(eli, Q1).getByText("Your group was counted").waitFor();
  await view(ada, "mine");
  check(!(await question(ada, Q1).getByText("Groups that answered").count()), "a tally shows before the daily release");
});
await step("after the daily release the tally shows totals and notes, and no group", async () => {
  tick(84);
  await view(ada, "mine");
  const q = question(ada, Q1);
  await q.getByText("Tally ready").waitFor();
  const text = await q.innerText();
  for (const t of [NOTE_BEA, NOTE_CY, "2 tried", "1 couldn't reproduce it", "1 got it to work"]) check(text.includes(t), `missing: ${t}`);
  check(!/reef lab|soil lab|g_bea|u_bea|Bea Live|Cy Live/.test(text), "the tally names a group or a person");
  await shot(ada, "3-tally");
  await ada.page.setViewportSize(PHONE);
  await fits(ada.page);
  await shot(ada, "3-tally-phone");
  await ada.page.setViewportSize({ width: 1280, height: 900 });
});
await step("the asker's notification opens My questions", async () => {
  await ada.go("/notifications");
  await ada.page.getByRole("link", { name: /tally is ready/i }).first().click();
  await ada.page.waitForURL(/view=mine/);
  await question(ada, Q1).waitFor();
});
await step("opt-out, then change and ask again: the old one goes, the opted-out group gets nothing", async () => {
  await settings(eli, "g_eli", false);
  await view(ada, "mine");
  await question(ada, Q1).getByRole("button", { name: "Change and ask again" }).click();
  const form = ada.page.getByRole("form", { name: "Change the question" });
  await form.getByLabel("Your question").fill(Q2);
  await form.getByRole("button", { name: "Send the new wording" }).click();
  await question(ada, Q2).getByText("Waiting for answers").waitFor();
  check(!(await question(ada, Q1).count()), "the old wording is still listed");
  tick(96);
  await view(bea, "answer", "g_bea");
  await arrived(bea, Q2).waitFor();
  check(!(await arrived(bea, Q1).count()), "the old question is still in the inbox");
  await view(eli, "answer", "g_eli");
  await eli.page.getByText("Your group gets no questions").waitFor();
  check(!(await arrived(eli, Q2).count()), "an opted-out group got the question");
  await settings(eli, "g_eli", true);
});
await step("end it while a group is answering (the group is told why), then delete it", async () => {
  await view(cy, "answer", "g_cy");
  const late = arrived(cy, Q2);
  await late.getByRole("button", { name: "Answer", exact: true }).click();
  await view(ada, "mine");
  const q = question(ada, Q2);
  await q.getByRole("button", { name: "End now" }).click();
  await ada.page.getByRole("button", { name: "Yes, end it" }).click();
  await q.getByText(/^(Ending|Ended without a tally)$/).waitFor();
  cy.expected.push(/^40[49] POST \/v1\/tally\/inbox\/[^/]+\/respond/);
  const form = late.getByRole("form", { name: "Answer for the group" });
  await form.getByRole("radio", { name: "No, we have not tried it" }).check();
  await form.getByRole("button", { name: "Send answer" }).click();
  await late.getByRole("alert").getByText(/ended or withdrew|has ended/).waitFor();
  await shot(cy, "4-late-phone");
  await view(bea, "answer", "g_bea");
  check(!(await arrived(bea, Q2).getByRole("button", { name: "Answer", exact: true }).count()), "an ended question still takes answers");
  await shot(bea, "4-ended-inbox");
  await view(ada, "mine");
  await question(ada, Q2).getByRole("button", { name: "Delete" }).click();
  await ada.page.getByRole("button", { name: "Yes, delete" }).click();
  await question(ada, Q2).waitFor({ state: "detached" });
});
await step("main screens fit 390px, dark theme", async () => {
  for (const tabName of ["ask", "mine", "answer", "group"]) {
    await view(cy, tabName, "g_cy");
    await cy.page.waitForTimeout(600);
    await fits(cy.page);
    await shot(cy, `5-phone-${tabName}`);
  }
  await ada.page.emulateMedia({ colorScheme: "dark" });
  await view(ada, "ask");
  await shot(ada, "6-dark");
});
await step("put the three groups' settings back", async () => {
  for (const [m, gid] of labs) {
    const r = await m.api("PUT", `/tally/groups/${gid}/settings`, { opted_out: false, topics: [], topics_only: false });
    check(r.status === 200, `settings of ${gid}: ${r.status}`);
  }
});
await finish();
