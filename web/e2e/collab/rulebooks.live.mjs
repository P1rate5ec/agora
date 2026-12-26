// Rulebooks on the real API, by the two members of one group: propose, preview, vote, adopted, amended, compared, a
// title that takes its shares from the rulebook, an objection, a refused and a withdrawn proposal. The title register
// needs AGORA_FLAG_IP_TITLES=1 on the API.
import { createHash } from "node:crypto";
import { join } from "node:path";
import { fits, PHONE, pick, RUN, start } from "./lib.mjs";

const { member, step, finish } = await start("rulebooks");
const G = "g_ada", HOME = `/rulebooks?group=${G}`;
const must = (ok, why) => { if (!ok) throw new Error(why); };
const shot = (m, name) => process.env.AGORA_LIVE_SHOTS && m.page.screenshot({ path: join(process.env.AGORA_LIVE_SHOTS, `rb-${name}.png`), fullPage: true });
const ada = await member("u_ada"), dee = await member("u_dee"), bea = await member("u_bea");
const overview = async () => (await ada.api("GET", `/rulebooks/groups/${G}`)).body;
const left = (await overview()).pending;  // an earlier run that stopped half-way
if (left) await ada.api("POST", `/rulebooks/groups/${G}/rulebooks/${left.id}/withdraw`);

/** Fill the form and start the vote. */
async function propose(m, note, change = async () => undefined) {
  await m.page.waitForTimeout(15000);  // a form that previews asks a lot: stay under the per-member rate limit
  await m.go(HOME);
  await change(m.page);
  await m.page.getByLabel("Note to members (optional)").fill(note);
  await m.page.getByRole("table").waitFor();
  await shot(m, `propose-${note.split(" ")[0]}`);
  await m.page.getByRole("button", { name: "Put it to a vote" }).click();
  await m.page.getByRole("button", { name: "Start the vote" }).click();
  await m.page.getByRole("heading", { name: /^Vote open/ }).waitFor();
}
async function vote(m, choice) {
  for (let n = 0; n < 4; n += 1) {  // again when the member is over the rate limit
    await m.go(HOME);
    const [r] = await Promise.all([m.page.waitForResponse((x) => x.request().method() === "POST" && x.url().endsWith("/vote")),
      m.page.getByRole("button", { name: choice }).click()]);
    if (r.status() !== 429) return;
    await m.page.waitForTimeout(20000);
  }
}
let first = 0, titleId = "";
const TITLE = `rulebooks title ${RUN}`;

await step("a first rulebook is proposed, both vote yes, it is in force", async () => {
  await propose(ada, `first ${RUN}`, (p) => p.getByRole("radio", { name: /^Equal shares/ }).check());
  await shot(ada, "vote-open");
  await vote(ada, "Vote yes");
  await ada.page.getByText(/You voted yes/).waitFor();
  must((await overview()).pending, "one of two votes adopted it");
  await vote(dee, "Vote yes");
  await dee.page.getByRole("heading", { name: /^In force: version/ }).waitFor();
  await dee.page.getByText(`first ${RUN}`).first().waitFor();
  const o = await overview();
  first = o.active.version;
  must(o.active.params.notice === `first ${RUN}` && !o.pending, JSON.stringify(o.active));
  await dee.page.getByRole("list", { name: "Shares today" }).getByText("50%").first().waitFor();
});
await step("the notice opens this group's rulebook", async () => {
  await ada.go("/notifications");
  await ada.page.getByRole("link", { name: /adopted a new rulebook/ }).first().click();
  await ada.page.getByRole("heading", { name: `In force: version ${first}` }).waitFor();
});
await step("a plain member proposes an amendment with a preview; it replaces the first", async () => {
  await propose(dee, `second ${RUN}`, async (p) => {
    await p.getByRole("radio", { name: /^Funder or employer first/ }).check();
    await p.getByLabel("Funder or employer", { exact: true }).fill("City Fund");
    await p.getByLabel("Their share (percent)").fill("40");
    await p.getByRole("row", { name: /City Fund.*40%/ }).waitFor();
  });
  await dee.page.getByRole("list", { name: "What this vote would change" }).getByText(/City Fund/).waitFor();
  await vote(dee, "Vote yes");
  await vote(ada, "Vote yes");
  await ada.page.getByRole("heading", { name: `In force: version ${first + 1}` }).waitFor();
  await shot(ada, "in-force");
});
await step("two versions are compared", async () => {
  await pick(ada.page, "From", new RegExp(`^Version ${first} `));
  await pick(ada.page, "To", new RegExp(`^Version ${first + 1} `));
  await ada.page.getByRole("list", { name: "Differences" }).getByText(/Equal shares → Funder or employer first/).waitFor();
  await shot(ada, "compare");
});
await step("an admin notes what the research office said", async () => {
  await ada.page.getByText("Record an acknowledgement").click();
  await ada.page.getByLabel("Office", { exact: true }).fill("Research office");
  await ada.page.getByLabel("What they acknowledged").fill(`They read version ${first + 1}.`);
  await ada.page.getByLabel("Date").fill(new Date(Date.now() - 86400000).toISOString().slice(0, 10));
  await ada.page.getByRole("button", { name: "Save note" }).click();
  await ada.page.getByText(/They read version/).first().waitFor();
});
await step("a new group title takes its shares from the rulebook; the other member objects", async () => {
  const r = await ada.api("POST", "/ipregistry/titles", { item_kind: "dataset", title: TITLE, group_id: G, visibility: "group", sha256: createHash("sha256").update(RUN).digest("hex") });
  must(r.status < 300, `${r.status} ${JSON.stringify(r.body)}`);
  titleId = r.body.id;
  const p = dee.page;
  await dee.go("/notifications");
  await p.getByRole("link", { name: /Check the shares on a new title/ }).first().click();
  const row = p.getByRole("listitem").filter({ has: p.getByRole("heading", { name: TITLE }) });
  await row.getByRole("list", { name: `Shares of ${TITLE}` }).getByText("City Fund").waitFor();
  await row.getByRole("button", { name: "Object to these shares" }).click();
  await row.getByLabel("Why these shares are wrong").fill("The fund paid for another project.");
  await shot(dee, "object");
  await row.getByRole("button", { name: "Send objection" }).click();
  await row.getByText(/You: The fund paid/).waitFor();
  await row.getByText("In dispute").waitFor();
  await shot(dee, "disputed");
  await ada.go("/notifications");
  await ada.page.getByRole("link", { name: /objected to a title/ }).first().click();
  await ada.page.getByText(/Dee Live: The fund paid/).first().waitFor();
  await row.getByRole("button", { name: "Withdraw my objection" }).click();
  await row.getByRole("button", { name: "Withdraw", exact: true }).click();
  await row.getByText(/\(withdrawn\)/).waitFor();
});
await step("the group says no: the proposal is not adopted", async () => {
  await propose(ada, `third ${RUN}`);
  await vote(ada, "Vote yes");
  await vote(dee, "Vote no");
  await dee.page.getByRole("heading", { name: "Propose a change" }).waitFor();
  const o = await overview();
  must(o.active.version === first + 1 && o.history.at(-1).status === "rejected", JSON.stringify(o.history.at(-1)));
  await dee.page.getByText(/^Version \d+: .*not passed/).first().waitFor();
});
await step("a withdrawn proposal ends its vote in Governance too", async () => {
  await propose(dee, `fourth ${RUN}`);
  const { proposal_id: vid } = (await overview()).pending;
  await dee.page.getByRole("button", { name: "Withdraw proposal" }).click();
  await dee.page.getByRole("button", { name: "Withdraw", exact: true }).click();
  await dee.page.getByRole("heading", { name: "Propose a change" }).waitFor();
  const gone = (await ada.api("GET", `/governance/proposals/${vid}`)).body;
  must(gone.status !== "open", `the vote is still ${gone.status}`);
  must((await ada.api("POST", `/governance/proposals/${vid}/vote`, { choice: "yes" })).status >= 400, "a vote on it still counts");
  await ada.go("/governance");
  await pick(ada.page, "Group", "Ada soil lab");
  await ada.page.waitForLoadState("networkidle");
  await shot(ada, "governance");
});
await step("a stranger sees nothing", async () => {
  must((await bea.api("GET", `/rulebooks/groups/${G}`)).status === 404, "an outsider can read it");
  must((await bea.api("POST", `/rulebooks/titles/${titleId}/object`, { reason: "x" })).status === 404, "an outsider can object");
  bea.expected.push(/^404 GET \/v1\/(rulebooks|ledger)\/groups\//, /^403 GET \/v1\/ledger/);
  await bea.go(HOME);
  await shot(bea, "stranger");
});
await step("the screen fits a phone", async () => {
  const phone = await member("u_dee", PHONE);
  await phone.go("/rulebooks");
  await fits(phone.page);
  await phone.go(HOME);
  await phone.page.getByRole("heading", { name: /^In force/ }).waitFor();
  await fits(phone.page);
  await shot(phone, "phone");
});
await finish();
