// Assists live walk: write, correct, accept shown and hidden, the profile block seen by a third member, the seal
// check with an altered copy, decline, withdraw while the other side still has it open. See lib.mjs for env.
// A person may thank the same person once a week, so each run takes pairs not used yet (about four runs a week).
import { PHONE, RUN, fits, start } from "./lib.mjs";

const { member, step, finish } = await start("assists");
const SHOTS = process.env.AGORA_LIVE_WEB_SHOTS;
const IDS = ["u_ada", "u_bea", "u_cy", "u_eli", "u_dee"];
const people = {};
for (const id of IDS) people[id] = await member(id, id === "u_cy" ? PHONE : undefined);
const names = {};
const shot = async (m, label) => { if (SHOTS) await m.page.screenshot({ path: `${SHOTS}/as-${label}.png`, fullPage: true }); };
const check = (ok, why) => { if (!ok) throw new Error(why); };
const text = (n) => `assists ${RUN} s${n}: found the unit error in my flux script, so I could finish the second chapter.`;

const pairs = [];
async function pickPairs() {
  for (const id of IDS) names[id] = (await people[id].api("GET", "/account/me")).body.display_name;
  const week = Date.now() - 7 * 86400e3;
  const used = new Set();
  const left = {};
  for (const id of IDS) {
    left[id] = (await people[id].api("GET", "/assists/limits")).body.left_today;
    for (const a of (await people[id].api("GET", "/assists/given?limit=100")).body) {
      if (Date.parse(a.created_at) > week) used.add(`${id}>${a.receiver_id}`);
    }
  }
  const taken = new Set();
  for (const distinct of [true, false]) {
    for (const g of IDS) {
      for (const r of IDS) {
        if (pairs.length === 4 || g === r || used.has(`${g}>${r}`) || pairs.some((p) => p.g === g && p.r === r)) continue;
        if (left[g] < 1 || (distinct && taken.has(g))) continue;
        pairs.push({ g, r });
        taken.add(g);
        left[g] -= 1;
      }
    }
  }
  check(pairs.length === 4, `only ${pairs.length} unused writer/receiver pairs left this week`);
}

async function write(n) {
  const { g, r } = pairs[n - 1];
  const m = people[g];
  const p = m.page;
  await m.go("/assists");
  await p.getByRole("tab", { name: "Write" }).click();
  const form = p.getByRole("form", { name: "Write a thank-you" });
  await form.getByRole("searchbox", { name: "Who helped you" }).fill(names[r]);
  await form.getByRole("list", { name: "Search results" }).getByRole("button", { name: names[r], exact: true }).click();
  await form.getByRole("textbox", { name: /What they did/ }).fill(text(n));
  await form.getByRole("button", { name: "Send thank-you" }).click();
  await p.getByRole("list", { name: "Thank-yous you wrote" }).getByText(text(n)).waitFor();
}
const row = (m, list, t) => m.page.getByRole("list", { name: list }).getByRole("listitem").filter({ hasText: t });
async function tab(m, name) {
  await m.go("/assists");
  await m.page.getByRole("tab", { name: new RegExp(name) }).click();
}
const idOf = async (n) => (await people[pairs[n - 1].g].api("GET", "/assists/given?limit=100")).body.find((a) => a.text.includes(`${RUN} s${n}`)).id;
const third = (n) => IDS.find((i) => i !== pairs[n - 1].g && i !== pairs[n - 1].r);
const fixed = `${text(1)} Thank you again.`;

await step("four unused writer/receiver pairs", pickPairs);
await step("write four thank-yous", async () => { for (let n = 1; n <= 4; n++) await write(n); await shot(people[pairs[3].g], "1-written"); });
await step("correct one before it is answered", async () => {
  const m = people[pairs[0].g];
  await tab(m, "Written");
  await row(m, "Thank-yous you wrote", text(1)).getByRole("button", { name: "Correct" }).click();
  const form = m.page.getByRole("form", { name: "Correct your thank-you" });
  await form.getByRole("textbox", { name: /What they did/ }).fill(fixed);
  await form.getByRole("button", { name: "Save changes" }).click();
  await row(m, "Thank-yous you wrote", fixed).getByText("corrected").waitFor();
});
await step("the receiver's notification opens the Received tab", async () => {
  const m = people[pairs[0].r];
  await m.go("/notifications");
  await m.page.getByRole("link", { name: /thanked you for your help/i }).first().click();
  await m.page.waitForURL(/\/assists\?tab=received/);
  await row(m, "Thank-yous you received", fixed).waitFor();
  await shot(m, "2-received");
});
await step("accept and show it", async () => {
  const m = people[pairs[0].r];
  await tab(m, "Received");
  const card = row(m, "Thank-yous you received", fixed);
  await card.getByRole("checkbox", { name: "Show it on my profile" }).check();
  await card.getByRole("button", { name: "Accept", exact: true }).click();
  await card.getByRole("switch", { name: "Show on my profile" }).waitFor();
  check(await card.getByRole("switch", { name: "Show on my profile" }).isChecked(), "switch is not on");
});
await step("accept another without showing it", async () => {
  const m = people[pairs[1].r];
  await tab(m, "Received");
  const card = row(m, "Thank-yous you received", text(2));
  await card.getByRole("button", { name: "Accept", exact: true }).click();
  await card.getByRole("switch", { name: "Show on my profile" }).waitFor();
  check(!(await card.getByRole("switch", { name: "Show on my profile" }).isChecked()), "shown without being asked");
});
await step("the writer's notification opens the Written tab", async () => {
  const m = people[pairs[0].g];
  await m.go("/notifications");
  await m.page.getByRole("link", { name: /thank-you was accepted/i }).first().click();
  await m.page.waitForURL(/\/assists\?tab=given/);
  await row(m, "Thank-yous you wrote", fixed).waitFor();
});
await step("another member sees the shown one on the profile, not the hidden one", async () => {
  const m = people[third(1)];
  await m.go(`/profile/${pairs[0].r}`);
  const block = m.page.getByRole("region", { name: "Assists" });
  await block.getByText(fixed).waitFor();
  await shot(m, "3-profile");
  await m.go(`/profile/${pairs[1].r}`);
  await m.page.getByRole("heading", { name: names[pairs[1].r] }).first().waitFor();
  check(!(await m.page.getByText(text(2)).count()), "a hidden thank-you shows on the profile");
});
await step("seal check: same text passes, an altered copy does not", async () => {
  const m = people[third(1)];
  await m.go(`/profile/${pairs[0].r}`);
  await m.page.getByRole("region", { name: "Assists" }).getByRole("listitem").filter({ hasText: fixed }).getByRole("link", { name: "Check the seal" }).click();
  await m.page.getByRole("heading", { name: "Unaltered" }).waitFor();
  const copy = m.page.getByRole("textbox", { name: /Compare a copy/ });
  await copy.fill(fixed.replace("second", "third"));
  await m.page.getByRole("button", { name: "Compare" }).click();
  await m.page.getByText(/^Different:/).waitFor();
  await copy.fill(fixed);
  await m.page.getByRole("button", { name: "Compare" }).click();
  await m.page.getByText(/^Same:/).waitFor();
  await shot(m, "4-seal");
});
await step("a third member cannot open a hidden one", async () => {
  const m = people[third(2)];
  const id = await idOf(2);
  m.expected.push(/^404 GET \/v1\/assists\/[^/]+\/verify/);
  await m.go(`/assists/${id}`);
  await m.page.getByText(/This thank-you is not available/).waitFor();
});
await step("decline one", async () => {
  const m = people[pairs[2].r];
  await tab(m, "Received");
  const card = row(m, "Thank-yous you received", text(3));
  await card.getByRole("button", { name: "Decline", exact: true }).click();
  await m.page.getByRole("button", { name: "Yes, decline" }).click();
  await card.getByRole("button", { name: "Accept", exact: true }).waitFor({ state: "detached" });
  await tab(people[pairs[2].g], "Written");
  await row(people[pairs[2].g], "Thank-yous you wrote", text(3)).getByText(/declined/i).waitFor();
});
await step("withdraw one that the receiver still has open: accepting then says why not", async () => {
  const { g, r } = pairs[3];
  const rec = people[r];
  await tab(rec, "Received");
  const stale = row(rec, "Thank-yous you received", text(4));
  await stale.waitFor();
  const w = people[g];
  await tab(w, "Written");
  const card = row(w, "Thank-yous you wrote", text(4));
  await card.getByRole("button", { name: "Withdraw" }).click();
  await w.page.getByRole("button", { name: "Yes, withdraw" }).click();
  await w.page.getByText("You withdrew this. Its words were erased.").first().waitFor();
  rec.expected.push(/^404 POST \/v1\/assists\/[^/]+\/respond/);
  await stale.getByRole("button", { name: "Accept", exact: true }).click();
  await rec.page.getByText("That thank-you was withdrawn and is no longer here.").waitFor();
  await shot(rec, "5-late");
  await stale.waitFor({ state: "detached" });
});
await step("main screens fit 390px", async () => {
  const m = people.u_cy;
  for (const path of ["/assists", "/assists?tab=received", "/assists?tab=given", `/profile/${pairs[0].r}`]) {
    await m.go(path);
    await m.page.waitForTimeout(500);
    await fits(m.page);
    await shot(m, `6-phone-${path.replace(/\W+/g, "-")}`);
  }
});
await step("dark theme renders", async () => {
  await people.u_ada.page.emulateMedia({ colorScheme: "dark" });
  await people.u_ada.go("/assists?tab=received");
  await shot(people.u_ada, "7-dark");
});
await finish();
