// Favor Loops live walk: three members whose offers and needs close a circle, the nightly search, accept by all,
// notes, every part confirmed, thank-yous in Assists; then a decline and a step-out. See lib.mjs for env.
import { DESK, PHONE, RUN, fits, start } from "./lib.mjs";

const { member, step, finish } = await start("favor-loops");
const SHOTS = process.env.AGORA_LIVE_WEB_SHOTS;
const ada = await member("u_ada");
const bea = await member("u_bea");
const cy = await member("u_cy", PHONE);
const admin = await member("u_ada:admin");
const all = [ada, bea, cy];
const names = {};
const shot = async (m, label) => { if (SHOTS) await m.page.screenshot({ path: `${SHOTS}/fl-${label}.png`, fullPage: true }); };
const check = (ok, why) => { if (!ok) throw new Error(why); };
const main = (m) => m.page.locator("main");
const mark = (round, i) => `favor-loops ${RUN} r${round}-${i}`;
const KINDS = ["Code review", "Proofreading", "Computing time"];
const HELP = ["Python script review", "Grant abstract proofreading", "Cluster hours for a simulation"];

async function clearOld() {
  for (const m of all) {
    names[m.id] = (await m.api("GET", "/account/me")).body?.display_name;
    for (const l of (await m.api("GET", "/favorloops/loops/mine")).body ?? []) {
      if (l.status === "proposed") await m.api("POST", `/favorloops/loops/${l.id}/respond`, { accept: false });
      if (l.status === "active" && l.can_leave) await m.api("POST", `/favorloops/loops/${l.id}/leave`);
    }
    for (const i of (await m.api("GET", "/favorloops/items/mine")).body ?? []) {
      if (i.title.startsWith("favor-loops ") && ["open", "paused", "review", "draft"].includes(i.status)) await m.api("DELETE", `/favorloops/items/${i.id}`);
    }
  }
}

async function list(m, kind, i, round) {
  const p = m.page;
  if (!p.url().endsWith("/favor-loops") || round === 1) await m.go("/favor-loops");
  await p.getByRole("tab", { name: /offers and needs/i }).click();
  await p.getByRole("button", { name: "Add an offer or need" }).click();
  const form = p.getByRole("form", { name: "New listing" });
  await form.getByText(kind === "offer" ? "I can offer" : "I need", { exact: true }).click();
  await form.getByLabel("Kind of help").click();
  await p.getByRole("option", { name: KINDS[i] }).click();
  await form.getByLabel("Title").fill(`${mark(round, i)} ${HELP[i]}`);
  await form.getByLabel(/Keywords/).fill(`fl${RUN}${round}${i}, ${HELP[i].split(" ")[0]}`);
  await form.getByRole("button", { name: "Add listing" }).click();
  await p.getByRole("heading", { name: `${mark(round, i)} ${HELP[i]}` }).waitFor();
}

// i: 0 ada->bea, 1 bea->cy, 2 cy->ada
async function circle(round) {
  for (let i = 0; i < 3; i++) {
    await list(all[i], "offer", i, round);
    await list(all[(i + 1) % 3], "need", i, round);
  }
}

const card = (m, round) => m.page.locator("article").filter({ hasText: `${mark(round, "")}`.trim() }).first();
async function open(m, round) {
  await m.go("/favor-loops");
  await card(m, round).waitFor();
  return card(m, round);
}
async function search() {
  const r = await admin.api("POST", "/favorloops/run");
  check(r.status === 200 && r.body.loop_ids.length >= 1, `search found no loop: ${JSON.stringify(r.body)}`);
}

await step("clear listings and loops left by earlier runs", clearOld);
await step("three members list an offer and a need each", () => circle(1));
await shot(cy, "1-listings-phone");
await step("no sideways scroll on listings at 390px", () => fits(cy.page));
await step("the nightly search proposes a loop of three", search);
await step("each member is notified and the notification opens the loop", async () => {
  for (const m of all) {
    await m.go("/notifications");
    await m.page.getByRole("link", { name: /favor loop is proposed/i }).first().click();
    await m.page.waitForURL(/favor-loops\?loop=/);
    await card(m, 1).waitFor();
  }
});
await step("before everyone accepts, no names show", async () => {
  const text = await (await open(ada, 1)).innerText();
  check(text.includes("Person "), "no anonymous label");
  check(!text.includes(names.u_bea) && !text.includes(names.u_cy), "a name shows before acceptance");
  await shot(ada, "2-proposed");
  await open(cy, 1);
  await fits(cy.page);
  await shot(cy, "2-proposed-phone");
});
await step("all three accept and the loop is on", async () => {
  for (const m of all) {
    const c = await open(m, 1);
    await c.getByRole("button", { name: "Accept", exact: true }).click();
    await c.getByText(m === cy ? /Arrange the details/ : /Waiting for the others/).first().waitFor();
  }
  const text = await (await open(ada, 1)).innerText();
  check(text.includes(names.u_bea) && text.includes(names.u_cy), "names are missing once on");
});
await step("notes go from one member to the others", async () => {
  const c = await open(ada, 1);
  await c.getByLabel("Write a note").fill(`favor-loops ${RUN}: Tuesday at ten works for me.`);
  await c.getByRole("button", { name: "Send note" }).click();
  await c.getByRole("list", { name: "Notes" }).getByText("Tuesday at ten").waitFor();
  await (await open(bea, 1)).getByText(`favor-loops ${RUN}: Tuesday at ten`).waitFor();
  await shot(bea, "3-active");
});
await step("each receiver confirms their part; the loop finishes", async () => {
  for (const m of all) {
    const c = await open(m, 1);
    await c.getByLabel(/What was the help/).fill(`favor-loops ${RUN}: the help arrived and unblocked my analysis for this week.`);
    await c.getByRole("button", { name: "Confirm I got this help" }).click();
    await c.getByText(/Your thank-you was sent|thank-you was not recorded/).waitFor();
  }
  const c = await open(ada, 1);
  await c.getByText("Finished", { exact: true }).waitFor();
  await shot(ada, "4-finished");
});
await step("the thank-yous arrive in Assists and the link leads there", async () => {
  const c = await open(ada, 1);
  if (await c.getByText("Your thank-you was sent").count()) {
    await c.getByRole("link", { name: "See your thank-yous" }).click();
    await ada.page.waitForURL(/\/assists/);
  }
  for (const m of all) {
    const got = (await m.api("GET", "/assists/received")).body.filter((a) => a.text.includes(`favor-loops ${RUN}`));
    const sent = (await m.api("GET", "/favorloops/loops/mine")).body[0].legs.find((l) => l.you_give);
    if (!got.length) {
      console.log(`  note: ${m.id} got no thank-you (assists allows one per pair per week): status ${sent.status}`);
      continue;
    }
    await m.go("/assists");
    await m.page.getByRole("tab", { name: /Received/ }).click();
    await m.page.getByText(got[0].text).first().waitFor();
    await shot(m, `5-assists-${m.id.slice(2)}`);
  }
});

await step("decline: a second loop is proposed and one member declines", async () => {
  await circle(2);
  await search();
  const c = await open(bea, 2);
  await c.getByRole("button", { name: "Decline", exact: true }).click();
  await bea.page.getByRole("button", { name: "Yes, decline" }).click();
  await c.getByText("Not taken up").waitFor();
  const other = await open(cy, 2);
  await other.getByText("Not taken up").waitFor();
  await shot(cy, "6-declined-phone");
  check(!(await other.getByRole("button", { name: "Accept" }).count()), "a declined loop still offers Accept");
});
await step("after a decline the listings are open again", async () => {
  await ada.go("/favor-loops");
  await ada.page.getByRole("tab", { name: /offers and needs/i }).click();
  const row = ada.page.locator("li").filter({ hasText: `${mark(2, 0)}` });
  await row.getByText("Looking for a loop").waitFor();
  for (const m of all) {
    for (const i of (await m.api("GET", "/favorloops/items/mine")).body) if (i.title.startsWith(mark(2, "")) && i.status === "open") await m.api("DELETE", `/favorloops/items/${i.id}`);
  }
});

await step("stepping out: a third loop goes on and one member steps out", async () => {
  await circle(3);
  await search();
  for (const m of all) {
    const c = await open(m, 3);
    await c.getByRole("button", { name: "Accept", exact: true }).click();
    await c.getByText(m === cy ? /Arrange the details/ : /Waiting for the others/).first().waitFor();
  }
  const c = await open(cy, 3);
  await c.getByRole("button", { name: "Step out of this loop" }).click();
  await cy.page.getByRole("button", { name: "Yes, step out" }).click();
  await c.getByText(/Your part is closed|Cancelled|Finished/).first().waitFor();
  await fits(cy.page);
  await shot(cy, "7-stepped-out-phone");
  await open(ada, 3);
  await shot(ada, "7-after-step-out");
  await cy.page.getByRole("tab", { name: /offers and needs/i }).click();
  await cy.page.locator("li").filter({ hasText: mark(3, 2) }).getByText("Paused").waitFor();
});
await step("the one favour left can still be confirmed", async () => {
  const c = await open(bea, 3);
  await c.getByLabel(/What was the help/).fill(`favor-loops ${RUN}: round three help arrived, thank you, it unblocked my figure.`);
  await c.getByRole("button", { name: "Confirm I got this help" }).click();
  await c.getByText("Finished", { exact: true }).waitFor();
});
await step("dark and light theme render", async () => {
  await open(ada, 3);
  for (const scheme of ["dark", "light"]) {
    await ada.page.emulateMedia({ colorScheme: scheme });
    await shot(ada, `8-${scheme}`);
  }
});
await finish();
