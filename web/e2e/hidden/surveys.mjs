// surveys: a free group poll whose totals stay closed below five answers, one with five answers, an Agora-wide survey
// paid by card with its results threshold, withdrawing, a sponsored one that staff refuses and refunds.
import { check, choose, confirm, download, expectStatus, fits, helper, isOn, must, open, outsiderSees, press, sees, settle, step, tab, text } from "./lib.mjs";

const POLL = "Where shall we dig next", STUDY = "How labs share soil samples";

export default async function surveys(w) {
  const { ada, bea, cyrus, dana, oskar, stella, group } = w;
  const st = {};
  const everyone = [bea, dana, cyrus, oskar, stella];
  const form = () => ada.page.getByRole("form", { name: "New survey" });
  const question = async (i, words, options) => {
    const q = form().getByRole("group", { name: `Question ${i}` });
    await q.getByLabel("Question text").fill(words);
    if (options) await q.getByLabel(/^Options/).fill(options.join("\n"));
    return q;
  };
  const poll = async (title) => {
    await open(ada, "/surveys");
    await tab(ada, "New survey");
    await choose(ada, form().getByRole("combobox", { name: "Group", exact: true }), group.name);
    await form().getByLabel("Title").fill(title);
    await question(1, "Which field?", ["North field", "South field"]);
    await press(ada, "Save draft", form());
    await ada.page.waitForURL(/\/surveys\/[^/]+$/);
    await press(ada, "Publish");
    await sees(ada, "Group members can answer. Totals appear after you close the poll.");
    return new URL(ada.page.url()).pathname.split("/").pop();
  };
  const take = async (m, title, picks, consent) => {
    await open(m, "/surveys");
    await press(m, title, m.page, "link");
    await m.page.waitForURL(/\/take$/);
    const f = m.page.getByRole("form", { name: "Answer survey" });
    for (const p of picks) await f.getByLabel(p, { exact: true }).check();
    if (consent) await f.getByLabel(/I have read this and agree/).check();
    await m.page.waitForTimeout(2100 * picks.length);  // the server refuses answers faster than a person can read
    await press(m, "Send answers", f);
    await sees(m, "Thank you. Your answers were recorded anonymously.");
  };
  const join = async (m) => {
    const j = await must(m, "POST", `/groups/${group.id}/join-requests`, {});
    await must(ada, "POST", `/groups/${group.id}/join-requests/${j.id}/approve`, {});
  };
  /** By card: exactly the price, on the payment page, then back to the survey. */
  const payByCard = async (id) => {
    expectStatus(ada, 402, `/surveys/${id}/publish`);
    await confirm(ada, "Pay and publish", /^Pay CAD/);
    await press(ada, "Pretend to pay");
    await sees(ada, /The payment arrived/);
    await open(ada, `/surveys/${id}`);
  };
  await step("surveys: a free group poll; with two answers no totals are shown, ever", async () => {
    st.small = await poll(POLL);
    await take(bea, POLL, ["North field"]);
    await take(dana, POLL, ["South field"]);
    await open(ada, `/surveys/${st.small}`);
    await sees(ada, "Group poll results appear when the poll closes");
    await confirm(ada, "Close now", "Close it");
    await sees(ada, /Fewer than 5 people answered/);
    check(!/North field.{0,20}\b1\b/.test(await text(ada)), "a single answer is shown");
  });
  await step("surveys: a member cannot answer twice, can withdraw and answer again", async () => {
    await join(cyrus);
    st.poll = await poll("Which day suits the lab");
    await take(bea, "Which day suits the lab", ["North field"]);
    expectStatus(bea, 409, `/surveys/${st.poll}`);
    await open(bea, `/surveys/${st.poll}/take`);
    await sees(bea, "You already answered this survey.");
    await open(bea, "/surveys");
    await tab(bea, "Answered");
    await confirm(bea, "Withdraw my answers", "Withdraw", undefined, bea.page.getByRole("listitem").filter({ hasText: "Which day suits the lab" }));
    await sees(bea, "Your answers were withdrawn and deleted.");
  });
  await step("surveys: an outsider sees no group poll", () =>
    outsiderSees(oskar, ["/surveys", `/surveys/${st.poll}`, `/surveys/${st.poll}/take`, `/surveys/${st.small}/take`], [POLL, "Which day suits the lab", "North field"], [st.poll, st.small]));
  await step("surveys: with five answers the closed poll shows totals, small counts hidden, and exports", async () => {
    for (const m of [stella, oskar]) await join(m);
    for (const m of everyone) await take(m, "Which day suits the lab", ["South field"]);
    await open(ada, `/surveys/${st.poll}`);
    await confirm(ada, "Close now", "Close it");
    await sees(ada, /Totals from 5 people/);
    const d = await download(ada, () => press(ada, "Download summary (JSON)"));
    const body = d.bytes.toString();
    check(JSON.parse(body) && !everyone.flatMap((m) => [m.id, m.name]).some((x) => body.includes(x)), "the export names who answered");
  });
  if (!isOn("payments")) {
    await step("surveys: with payments off an Agora-wide survey can be drafted, and says why it cannot be posted", async () => {
      await open(ada, "/surveys");
      await tab(ada, "New survey");
      await choose(ada, form().getByRole("combobox", { name: "Who answers" }), /Agora-wide/);
      await form().getByLabel("Title").fill(STUDY);
      await question(1, "Do you share samples?", ["Yes", "No"]);
      await form().getByLabel(/^Consent text/).fill("For a paper on sharing. We see totals only. You can withdraw while it is open.");
      await press(ada, "Save draft", form());
      await ada.page.waitForURL(/\/surveys\/[^/]+$/);
      await sees(ada, /not (available|open)|switched off/i);
      check(await ada.page.getByRole("button", { name: "Pay and publish" }).isDisabled(), "it offers to pay");
    });
    await step("surveys: nothing sticks out at 390", () => fits(ada, ["/surveys", `/surveys/${st.poll}`]));
    return;
  }
  await step("surveys: an Agora-wide survey without money in the wallet offers a top-up and stays a draft", async () => {
    await open(ada, "/surveys");
    await tab(ada, "New survey");
    await choose(ada, form().getByRole("combobox", { name: "Who answers" }), /Agora-wide/);
    await form().getByLabel("Title").fill(STUDY);
    await question(1, "Do you share samples?", ["Yes", "No"]);
    await form().getByLabel(/^Consent text/).fill("For a paper on sharing. We see totals only. You can withdraw while it is open.");
    await form().getByLabel("Fields (comma separated)").fill("Ecology");
    await form().getByLabel(/^People counted at a time/).fill("5");
    await press(ada, "Save draft", form());
    await ada.page.waitForURL(/\/surveys\/[^/]+$/);
    st.study = new URL(ada.page.url()).pathname.split("/").pop();
    expectStatus(ada, 402, `/surveys/${st.study}/publish`);
    const mine = await must(ada, "GET", "/payments/wallet?currency=CAD").catch(() => null);
    check(!mine || mine.balance_minor < 500, "the wallet already holds the price");
    await ada.page.getByRole("radio", { name: "My wallet" }).or(ada.page.getByRole("button", { name: "My wallet" })).first().click();
    await confirm(ada, "Pay and publish", /^Pay CAD/);
    await sees(ada, /Your wallet is short by/);
    await ada.page.getByRole("button", { name: "Top up the wallet" }).waitFor();
  });
  await step("surveys: ada pays once by card and it goes live", async () => {
    await open(ada, `/surveys/${st.study}`);
    await payByCard(st.study);
    await sees(ada, /Members can answer/);
    await sees(ada, /Paid 5\.00\sCAD/);
  });
  await step("surveys: only members who opted in are offered it; with five answers the totals stay shut until she closes it", async () => {
    helper("sql", "UPDATE users SET created_at = created_at - interval '10 days'");
    await open(oskar, "/surveys");
    check(!(await text(oskar)).includes(STUDY), "it is offered to somebody who never opted in");
    for (const m of everyone) {
      await open(m, "/surveys");
      await m.page.getByLabel("Show me Agora-wide surveys I could answer").check();
      await press(m, "Save");
      await settle(m);
      await take(m, STUDY, ["Yes"], true);
    }
    await open(ada, `/surveys/${st.study}`);
    await sees(ada, /Results appear 5 answers at a time/);  // the newest five are held back while it is open
  });
  await step("surveys: comments carry pen names; closed, the totals of five answers show and name nobody", async () => {
    const f = bea.page.getByRole("form", { name: "Add a comment" });
    await f.getByLabel("Comment").fill("We post samples in padded bags.");
    await press(bea, "Post comment", f);
    await open(ada, `/surveys/${st.study}`);
    await sees(ada, "We post samples in padded bags.");
    await confirm(ada, "Close now", "Close it");
    await sees(ada, /Totals from 5 people/);
    const totals = await ada.page.getByRole("region", { name: "Results" }).innerText();
    for (const m of everyone) check(!totals.includes(m.name) && !totals.includes(m.id), `the totals name ${m.name}`);
  });
  await step("surveys: a sponsored survey waits for staff; refused, the price comes back", async () => {
    await open(ada, "/surveys");
    await tab(ada, "New survey");
    await choose(ada, form().getByRole("combobox", { name: "Who answers" }), /Agora-wide/);
    await form().getByLabel("Title").fill("Which probe would you buy");
    await question(1, "Which one?", ["Red", "Blue"]);
    await form().getByLabel(/^Consent text/).fill("A seller asks which colour you like. You can withdraw while it is open.");
    await form().getByLabel("This is sponsored (an ad)").check();
    await form().getByLabel(/^Sponsor name/).fill("Loam Labs");
    await press(ada, "Save draft", form());
    await ada.page.waitForURL(/\/surveys\/[^/]+$/);
    st.ad = new URL(ada.page.url()).pathname.split("/").pop();
    await payByCard(st.ad);
    await sees(ada, /staff are reviewing it/);
    await open(stella, "/surveys");
    await tab(stella, "Ad review");
    const card = stella.page.getByRole("listitem").filter({ hasText: "Which probe would you buy" }).first();
    await press(stella, "Refuse…", card);
    await card.getByLabel(/^What in the ad breaks the rule/).fill("It sells something this country does not allow.");
    await press(stella, "Refuse and refund", card);
    await sees(stella, "No sponsored surveys are waiting for review.");
    await open(ada, `/surveys/${st.ad}`);
    await sees(ada, "Refunded");
  });
  await step("surveys: nothing sticks out at 390", async () => {
    await fits(ada, ["/surveys", `/surveys/${st.study}`, `/surveys/${st.poll}`]);
    await fits(stella, ["/surveys"]);
  });
}
