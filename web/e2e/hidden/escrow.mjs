// escrow: a card deal from draft to payout with a round of changes, a dispute the arbiter divides, and a deal a group
// pays from its wallet after a vote. The card partner is the code's stand-in; this file sends its signed "paid" message.
import { createHmac } from "node:crypto";
import { API, apiAs, check, choose, download, fits, helper, isOn, open, outsiderSees, pickPerson, press, sees, settle, sheet, step, text, voteYes } from "./lib.mjs";
import { topUp } from "./payments.mjs";

/** What the card partner sends when the buyer has paid (dev and test only: the stand-in's fixed secret). */
export async function cardPaid(dealId) {
  const [[ref]] = JSON.parse(helper("sql", `SELECT hold_ref FROM escrow_deals WHERE id = '${dealId}'`));
  check(ref, "no payment was started for this deal");
  const body = JSON.stringify({ type: "funded", hold_ref: ref, event_id: `evt_${ref}` });
  const r = await fetch(`${API}/v1/escrow/webhooks/card`, { method: "POST", body,
    headers: { "Content-Type": "application/json", "X-Signature": createHmac("sha256", "test-webhook-secret").update(body).digest("hex") } });
  check(r.status < 300, `card message: ${r.status} ${await r.text()}`);
}

const idOf = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());
/** Press a button that opens a sheet, then the sheet's own button. */
export async function ask(m, label, yes, fill) {
  await press(m, label);
  if (fill) await fill(sheet(m));
  await press(m, yes, sheet(m));
  await sheet(m).waitFor({ state: "hidden" });
  await settle(m);
}
const sign = (m) => ask(m, "Sign the terms", "Sign", (s) => s.getByLabel("I have read every term on this page").check());

async function draft(m, { title, seller, arbiter, steps, group }) {
  await open(m, "/escrow");
  await press(m, "New deal");
  const f = m.page.getByRole("form", { name: "New deal" });
  if (group) await choose(m, f.getByRole("combobox", { name: "Who pays" }), new RegExp(group));
  await pickPerson(m, "Who does the work", seller, f);
  await f.getByLabel("Title").fill(title);
  await f.getByLabel("What is delivered").fill("A notebook that reproduces table 2");
  for (let i = 1; i < steps.length; i++) await press(m, "Add a step", f);
  for (const [i, [what, amount]] of steps.entries()) {
    const row = f.locator("fieldset.esc-ms").first();
    if (steps.length > 1) await row.getByRole("textbox", { name: /What is delivered|step/i }).nth(i).fill(what);
    await row.getByRole("textbox", { name: /Amount|Price/ }).nth(i).fill(amount);
  }
  if (arbiter) await pickPerson(m, /^Arbiter/, arbiter, f);
  await press(m, "Save draft", f);
  await m.page.waitForURL(/\/escrow\/[^/]+$/);
  return idOf(m);
}
const go = (m, id) => open(m, `/escrow/${id}`);

/** Both sign, the arbiter accepts, the seller connects a payout account, the buyer starts the payment, the money comes. */
async function signedAndPaid(buyer, seller, id, arbiter) {
  await go(buyer, id);
  await ask(buyer, "Send to the other side", "Send");
  await sign(buyer);
  if (arbiter) {
    await go(arbiter, id);
    await press(arbiter, "Accept the arbiter role");
    await sees(arbiter, /You, accepted/);
  }
  await go(seller, id);
  await sign(seller);
  await press(seller, "Set up payouts");
  await seller.page.getByRole("link", { name: "Continue at the payment partner" }).waitFor();
  await go(buyer, id);
  await press(buyer, "Pay by card");
  await buyer.page.getByRole("link", { name: "Open the payment page" }).waitFor();
  await cardPaid(id);
  await press(buyer, "I have paid, check now");
  await sees(buyer, "Paid, work can start");
}
async function deliver(m, id, note) {
  await go(m, id);
  await ask(m, /^Deliver (again )?step 1$/, "Mark as delivered", async (s) => {
    await s.getByLabel("What you delivered, and where it is").fill(note);
    await s.locator("input[type=file]").setInputFiles({ name: "table2.csv", mimeType: "text/csv", buffer: Buffer.from("site,n\na,1\n") });
    await s.getByText("table2.csv").waitFor();
  });
}

export default async function escrow({ ada, bea, dana, cyrus, oskar, group }) {
  const st = {};
  await step("escrow: ada writes a deal, both sign, bea connects payouts, ada pays by card", async () => {
    st.one = await draft(ada, { title: "Re-analysis of core A7", seller: "Bea Marsh", steps: [["", "120.00"]] });
    await sees(ada, "$120.00");
    await signedAndPaid(ada, bea, st.one);
  });
  await step("escrow: bea delivers, ada asks for changes, bea delivers again, ada accepts, bea is paid", async () => {
    await deliver(bea, st.one, "Notebook sent in our chat");
    await go(ada, st.one);
    await ask(ada, /^Ask for changes to step 1$/, "Send back", (s) => s.getByLabel(/^What is missing/).fill("Table 2 lacks the standard errors"));
    await go(bea, st.one);
    await sees(bea, "Table 2 lacks the standard errors");
    await deliver(bea, st.one, "Standard errors added");
    await go(ada, st.one);
    await ask(ada, /^Approve step 1 and pay$/, /^Accept and pay/);
    await sees(ada, "Paid to the seller");
    await sees(ada, /Paid out|Finished/);
    await go(bea, st.one);
    await sees(bea, "Paid to the seller");
    const f = await download(bea, () => press(bea, "Download the record"));
    check(JSON.parse(f.bytes.toString("utf8")) && /agora-deal/.test(f.name), "the record is not JSON");
  });
  await step("escrow: a deal with an arbiter is paid and goes into dispute", async () => {
    st.two = await draft(ada, { title: "Gene count table B2", seller: "Bea Marsh", arbiter: "Cyrus Vale", steps: [["", "200.00"]] });
    await signedAndPaid(ada, bea, st.two, cyrus);
    await deliver(bea, st.two, "Table attached in chat");
    await go(ada, st.two);
    await ask(ada, "Open a dispute", "Open the dispute", (s) => s.getByLabel("What went wrong").fill("Half of the samples are missing"));
    await sees(ada, "In dispute");
    await go(bea, st.two);
    await ask(bea, "Add to the case", "Add", (s) => s.getByLabel("What should be known").fill("The missing samples were never sent to me"));
    await sees(bea, "The missing samples were never sent to me");
  });
  await step("escrow: cyrus reads both sides and divides the money 40 to 60", async () => {
    await go(cyrus, st.two);
    await sees(cyrus, "Half of the samples are missing");
    await sees(cyrus, "The missing samples were never sent to me");
    await cyrus.page.getByRole("region", { name: "Your decision" }).getByText("Divide", { exact: true }).click();
    await cyrus.page.getByLabel(/^Share that goes back to the buyer/).fill("40");
    await sees(cyrus, "$80.00");
    await ask(cyrus, "Decide", "Decide for good");
    await go(ada, st.two);
    await sees(ada, /40% of the open money back to the buyer/);
    await sees(ada, "Back to the buyer");
    await sees(ada, "$80.00");
    await go(bea, st.two);
    await sees(bea, "$120.00");
  });
  if (isOn("payments")) await step("escrow: ada's group is the buyer, votes, pays from its wallet; the work is accepted", async () => {
    await topUp(ada, "100.00", `/payments?group=${group.id}`);
    const before = await balance(ada, group.id);
    st.three = await draft(ada, { title: "Group sensor calibration", seller: "Oskar Flint", group: "Quill soil lab", steps: [["", "80.00"]] });
    await ask(ada, "Send to the other side", "Send");
    await sign(ada);
    await go(oskar, st.three);
    await sign(oskar);
    await go(ada, st.three);
    await press(ada, "Open the group vote");
    await sees(ada, "The vote is open.");
    await voteYes([ada, bea, dana], "Quill soil lab", /Group sensor calibration/);
    await go(ada, st.three);
    await ask(ada, "Pay from the group's wallet", /^Pay .*80\.00/);
    await sees(ada, "Paid, work can start");
    await deliver(oskar, st.three, "Calibrated and documented");
    await go(ada, st.three);
    await ask(ada, /^Approve step 1 and pay$/, /^Accept and pay/);
    await sees(ada, /Paid out|Finished/);
    check(before - await balance(ada, group.id) === 8000, "the group's wallet did not pay exactly 80.00");
    await open(oskar, "/payments");
    await sees(oskar, /77\.60.USD/); // 80.00 less Agora's 3%
  });
  await step("escrow: the list shows finished deals, and each side's own", async () => {
    await open(ada, "/escrow");
    await ada.page.getByText(/^Finished \(\d/).click();
    for (const t of ["Re-analysis of core A7", "Gene count table B2", ...(isOn("payments") ? ["Group sensor calibration"] : [])]) await sees(ada, t);
  });
  await step("escrow: an outsider sees no deal", async () => {
    await outsiderSees(oskar, ["/escrow", `/escrow/${st.one}`, `/escrow/${st.two}`], ["Re-analysis of core A7", "Gene count table B2", "standard errors"], [`/escrow/deals/${st.one}`, `/escrow/deals/${st.two}`]);
    check(!/Approve|Sign the terms/.test(await text(oskar)), "deal actions are shown to an outsider");
  });
  await step("escrow: nothing sticks out at 390", () => fits(ada, ["/escrow", `/escrow/${st.one}`, `/escrow/${st.two}`]));
}
async function balance(m, groupId) {
  const r = await apiAs(m, "GET", `/payments/groups/${groupId}/wallet`);
  return r.body.balance_minor;
}
