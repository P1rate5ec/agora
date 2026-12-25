// Live walk of the Pro-Am Bridge through the real screens and API: amateur profile with equipment, a request with data
// fields, offer, choose, send data, send back, resend, accept, the Assist; declined and withdrawn offers; a risky
// request held and decided by a moderator; a deadline that passes. u_ada asks, u_bea and u_cy (phone) help.
import { RUN, PHONE, start, fits, isOn, pick } from "./lib.mjs";

const { member, step, finish } = await start("pro-am");
const ada = await member("u_ada");
// Assists allows one thank-you per pair a week: the helper is someone u_ada has not thanked lately, so re-runs work.
const given = isOn("assists") ? (await ada.api("GET", "/assists/given?limit=100")).body ?? [] : [];
const lately = new Set(given.filter((a) => Date.now() - Date.parse(a.created_at) < 7 * 864e5).map((a) => a.receiver_id));
const who = ["u_bea", "u_eli", "u_dee", "u_cy"].find((id) => !lately.has(id)) ?? "u_bea";
const other = who === "u_cy" ? "u_eli" : "u_cy";
const fresh = !lately.has(who);
const [bea, cy] = [await member(who), await member(other, PHONE)];  // "bea" helps, "cy" is turned down (phone)
const name = (m) => `${m.id[2].toUpperCase()}${m.id.slice(3)} Live`;
for (const m of [ada, bea, cy]) m.expected.push(/^404 GET \/v1\/proam\/profile$/);  // no amateur profile yet: normal
const title = `pro-am-walk ${RUN}`;
const risky = `pro-am-risky ${RUN}`;
let requestId = "";

const see = (m, text) => m.page.getByText(text).first().waitFor();
const click = (scope, name) => scope.getByRole("button", { name, exact: typeof name === "string" }).first().click();
const tab = (m, name) => m.page.getByRole("tab", { name }).click();
const card = (m, name) => m.page.getByRole("article", { name, exact: true });
async function openNotice(m, text, kind) {
  await m.go("/notifications");
  await m.page.locator(".notif-row", { hasText: text }).filter({ hasText: kind }).first().getByRole("link").first().click();
  await m.page.waitForURL(/pro-am\?tab=/);
  for (let n = 0; n < 4; n += 1) {  // over the shared members' rate limit: wait, then press Try again
    await m.page.waitForLoadState("networkidle");
    if (!(await m.page.getByText("too many requests").count())) return;
    await m.page.waitForTimeout(20000);
    await click(m.page, "Try again");
  }
}

async function profile(m, kind) {
  await m.go("/pro-am");
  await tab(m, "My profile");
  const form = m.page.getByRole("form", { name: "My amateur profile" });
  await form.getByLabel("Region").fill("CA-ON");
  if (!(await form.getByRole("group", { name: "Equipment 1" }).count())) await click(form, "Add equipment");
  const row = form.getByRole("group", { name: "Equipment 1" });
  await pick(row, "Kind", kind);
  await row.getByLabel("Model or details").fill("pro-am walk kit");
  await click(form, "Save profile");
  await see(m, "Profile saved.");
  await fits(m.page);
}

async function post(name, { hazard = false, credit = isOn("assists") ? "An Assist (signed thank-you)" : "Acknowledgement" } = {}) {
  const p = ada.page;
  await ada.go("/pro-am");
  await tab(ada, "My requests");
  await click(p, "Post a request");
  const form = p.getByRole("form", { name: "Post a request" });
  await form.getByLabel("Title").fill(name);
  await form.getByLabel("Exactly what to do").fill("Estimate the brightness of the variable star once on a clear evening.");
  const one = form.getByRole("group", { name: "Data field 1" });
  await one.getByLabel("Name").fill("magnitude");
  await one.getByLabel("Smallest (optional)").fill("2");
  await one.getByLabel("Largest (optional)").fill("12");
  await click(form, "Add a data field");
  const two = form.getByRole("group", { name: "Data field 2" });
  await two.getByLabel("Name").fill("sky");
  await pick(two, "Kind of answer", "One of a list");
  await two.getByLabel("Choices (comma separated)").fill("clear, hazy");
  await form.getByRole("checkbox", { name: "Telescope" }).check();
  await pick(form, "What they get", credit);
  if (hazard) await form.getByRole("checkbox", { name: /Involves a hazard/ }).check();
  await click(form, "Post request");
  await see(ada, hazard ? "Saved. Staff will check it before anyone else sees it." : "Posted. It is open to amateurs now.");
}

async function manage(name) {
  await ada.go("/pro-am?tab=requests");
  await click(card(ada, name), "Manage");
  return card(ada, name);
}

async function offer(m, name) {
  await m.go("/pro-am");
  await m.page.getByLabel("Words").fill(name);
  await click(m.page, "Show");
  await click(card(m, name), "Details");
  await card(m, name).getByLabel("Note to the researcher (optional)").fill("I have a telescope.");
  await click(card(m, name), "Offer to help");
  await see(m, /Offer sent\./);
}

await step("two amateurs set up profiles with equipment", async () => {
  await profile(bea, "Telescope");
  await profile(cy, "Camera");
});
await step("post a request with two data fields, credit an Assist", () => post(title));
await step("both find it and offer (one on a phone)", async () => {
  await offer(bea, title);
  await offer(cy, title);
  await fits(cy.page);
});
await step("the offer notification opens My requests; choose one, decline the other", async () => {
  await openNotice(ada, title, "offered to help");
  await click(card(ada, title), "Manage");
  const offers = card(ada, title).getByRole("listitem");
  await click(offers.filter({ hasText: name(bea) }), "Choose");
  await click(card(ada, title), "Choose them");
  await see(ada, "Chosen");
  await click(offers.filter({ hasText: name(cy) }), "Decline");
  await click(offers.filter({ hasText: name(cy) }), "Decline");
  await see(ada, "Declined");
  await openNotice(cy, title, "declined");
  await card(cy, title).getByText("The researcher did not take up this offer.").waitFor();
  await fits(cy.page);
});

async function send(magnitude, sky) {
  const c = card(bea, title);
  await click(c, "Send your data");
  const form = c.getByRole("form", { name: "Send your data" });
  await form.getByLabel("magnitude").fill(magnitude);
  await pick(form, "sky", sky);
  await click(form, "Send to the researcher");
  await c.getByText("Sent. The researcher has to check it.").waitFor();
}
await step("the chosen helper sends data from the acceptance notification", async () => {
  await openNotice(bea, title, "accepted");
  await send("7.4", "hazy");
});
await step("sent back with a reason, then sent again", async () => {
  await openNotice(ada, title, "submitted data");
  await click(card(ada, title), "Manage");
  await see(ada, "7.4");
  await click(card(ada, title), "Send back");
  await card(ada, title).getByRole("textbox", { name: /What needs to change/ }).fill("Please observe again on a clear night.");
  await click(card(ada, title).getByRole("form", { name: /What needs to change/ }), "Send back");
  await see(ada, "You wrote: Please observe again on a clear night.");
  await openNotice(bea, title, "not accepted");
  await card(bea, title).getByText("From the researcher: Please observe again on a clear night.").waitFor();
  await send("7.9", "clear");
});
await step("accept; the credit arrives as an Assist with its wording", async () => {
  const c = await manage(title);
  const credit = c.getByText(/^Credit: /);
  for (let n = 0; ; n += 1) {  // walks sharing these members can run into the per-member rate limit
    await click(c, "Accept");
    await click(c, "Accept");
    await credit.or(c.getByText("too many requests")).first().waitFor();
    if (await credit.count()) break;
    if (n === 3) throw new Error("still too many requests");
    await ada.page.waitForTimeout(20000);
  }
  await bea.go("/pro-am?tab=work");
  if (!isOn("assists")) return see(bea, "Promised: ");
  if (!fresh) {  // everyone was thanked this week: the refusal must be said to both sides, with a way to retry
    await c.getByRole("button", { name: "Record the credit again" }).waitFor();
    await card(bea, title).getByText("Your Assist has not been sent yet.").waitFor();
    console.log("     (no helper left who may be thanked this week: walked the refusal instead)");
    return;
  }
  await c.getByText("Credit: Sent as an Assist. It shows on the profile once accepted there.").waitFor();
  await card(bea, title).getByRole("link", { name: "Accept your Assist" }).click();
  const said = `Gathered data for my Pro-Am request '${title}', which unblocked it.`;
  await see(bea, said);
  await click(bea.page.getByRole("listitem").filter({ hasText: title }), "Accept");
  await see(bea, /Accepted\./);
  await bea.go("/pro-am?tab=profile");
  await bea.page.getByRole("region", { name: "My record" }).getByText(title).waitFor();
});

async function moderate(name, verdict, reason) {
  const mod = await member(`${other}:moderator`);
  await mod.go("/feature-queues");
  await tab(mod, /^Requests/);
  await click(mod.page, `${verdict} ${name}`);
  const dialog = mod.page.getByRole("dialog");
  await dialog.getByRole("textbox").fill(reason);
  await click(dialog, verdict);
  await mod.page.getByRole("button", { name: `${verdict} ${name}` }).waitFor({ state: "detached" });
  await mod.page.context().close();
}
await step("a risky request is held: nobody sees it", async () => {
  await post(risky, { hazard: true });
  await card(ada, risky).getByText("Being checked by staff").waitFor();
  await bea.go("/pro-am");
  await bea.page.getByLabel("Words").fill(risky);
  await click(bea.page, "Show");
  await see(bea, "No open requests match");
});
await step("you cannot review your own request", async () => {
  const self = await member("u_ada:moderator");
  self.expected.push(/^403 POST \/v1\/proam\/review-queue\//);
  const list = await self.api("GET", "/proam/review-queue?limit=200");
  const mine = list.body.find((r) => r.title === risky);
  await self.page.context().close();
  const r = await fetch(`${process.env.AGORA_LIVE_API_URL}/v1/proam/review-queue/${mine.id}`, {
    method: "POST", headers: { authorization: "Bearer dev:u_ada:moderator", "content-type": "application/json" },
    body: JSON.stringify({ accept: true, note: "own request" }),
  });
  if (r.status !== 403) throw new Error(`own review answered ${r.status}`);
});
await step("another moderator turns it down; the researcher is told why; edits and resends; it is approved", async () => {
  await moderate(risky, "Turn down", "Say how helpers stay safe in the dark.");
  await openNotice(ada, "Say how helpers stay safe", "not approved");
  await card(ada, risky).getByText("From staff: Say how helpers stay safe in the dark.").waitFor();
  await click(card(ada, risky), "Manage");
  await click(card(ada, risky), "Edit request");
  const form = ada.page.getByRole("form", { name: "Edit request" });
  await form.getByLabel("Safety notes (optional)").fill("Observe from your own balcony or garden, with someone at home.");
  await click(form, "Save changes");
  await card(ada, risky).getByText("Being checked by staff").waitFor();
  await moderate(risky, "Approve", "Safety notes are enough.");
  await openNotice(ada, "Safety notes are enough", "approved");
  await card(ada, risky).getByText("Waiting for someone to offer.").waitFor();
});
await step("an offer is withdrawn", async () => {
  await offer(cy, risky);
  await cy.go("/pro-am?tab=work");
  await click(card(cy, risky), "Withdraw");
  await click(card(cy, risky), "Withdraw");
  await card(cy, risky).getByText("You stepped back from this.").waitFor();
});
await step("a deadline passes: request and offer end, a new date reopens it", async () => {
  const name = `pro-am-expiry ${RUN}`;
  const made = await ada.api("POST", "/proam/requests", {
    title: name, kind: "observation", specs: "Count the stars you can see in the square of Pegasus.",
    data_format: { fields: { stars: { type: "integer" } } }, deadline: new Date(Date.now() + 25000).toISOString(),
  });
  if (made.status !== 201) throw new Error(JSON.stringify(made.body));
  requestId = made.body.id;
  await bea.api("POST", `/proam/requests/${requestId}/claim`, { note: "" });
  await ada.page.waitForTimeout(27000);
  await bea.go("/pro-am");
  await bea.page.getByLabel("Words").fill(name);
  await click(bea.page, "Show");
  await see(bea, "No open requests match");
  const c = await manage(name);
  await c.getByText("Past deadline").waitFor();
  await c.getByLabel("New deadline").fill(new Date(Date.now() + 10 * 864e5).toISOString().slice(0, 10));
  await click(c, "Reopen with this date");
  await c.getByText("Past deadline").first().waitFor({ state: "detached" });
  await offer(cy, name);
});
await finish();
