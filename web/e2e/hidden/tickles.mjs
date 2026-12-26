// tickles: a group's shared fiction. Proposals join by the group's votes, branches and rewrites, the reality meter with
// evidence, a public one an outsider can read and propose to but not vote on, a report that staff sees, archive.
import { check, choose, confirm, fits, open, outsiderSees, press, sees, settle, step, text } from "./lib.mjs";

const PRIVATE = "What if soil could talk", FIRST = "In the third spring the north field asked for rain.";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function tickles({ ada, bea, dana, oskar, stella, group }) {
  const st = {};
  const create = async (title, premise, kind, everyone) => {
    await open(ada, "/tickles");
    await ada.page.getByText("Start a tickle", { exact: true }).click();
    const f = ada.page.getByRole("form", { name: "New tickle" });
    await choose(ada, f.getByRole("combobox").first(), group.name);
    await f.getByLabel("Title").fill(title);
    await f.getByLabel("Premise").fill(premise);
    await choose(ada, f.getByRole("combobox", { name: "Kind" }), kind);
    if (everyone) await f.getByRole("radio", { name: "Everyone signed in" }).or(f.getByText("Everyone signed in", { exact: true })).first().click();
    await press(ada, "Create tickle", f);
    await ada.page.waitForURL(/\/tickles\/[^/]+$/);
    return last(ada);
  };
  const propose = async (m, words) => {
    const f = m.page.getByRole("form", { name: "Propose an addition" });
    await f.getByLabel("Your words").fill(words);
    await press(m, "Propose", f);
    await sees(m, words);
  };
  const vote = async (who, id, words, v = "yes") => {
    for (const m of who) {
      await open(m, `/tickles/${id}`);
      await m.page.getByRole("listitem").filter({ hasText: words }).getByRole("button", { name: `Vote ${v}` }).click();
      await settle(m);
    }
  };
  await step("tickles: ada starts one for her group and proposes the first entry", async () => {
    st.id = await create(PRIVATE, "The fields remember every plough.", "World-building");
    await propose(ada, FIRST);
  });
  await step("tickles: the group votes it into the canon", async () => {
    await vote([ada, bea], st.id, FIRST);
    await open(dana, `/tickles/${st.id}`);
    const canon = dana.page.getByRole("region", { name: "Canon" });
    if (!(await canon.innerText()).includes(FIRST)) await vote([dana], st.id, FIRST);
    await dana.page.getByRole("region", { name: "Canon" }).getByText(FIRST).waitFor();
  });
  await step("tickles: bea branches off, ada suggests a rewrite; both join by votes, the old words stay in the history", async () => {
    await open(bea, `/tickles/${st.id}`);
    await press(bea, "More for entry 1");
    await press(bea, "Branch from here");
    const f = bea.page.getByRole("form", { name: "Propose an addition" });
    await f.getByLabel(/^Branch name/).fill("Dry years");
    await propose(bea, "No rain came, and the field fell silent.");
    await open(ada, `/tickles/${st.id}`);
    await press(ada, "More for entry 1");
    await press(ada, "Suggest a rewrite");
    await propose(ada, "In the third spring the north field asked us for rain.");
    for (const words of ["No rain came, and the field fell silent.", "In the third spring the north field asked us for rain."]) {
      for (const m of [ada, bea, dana]) {
        await open(m, `/tickles/${st.id}`);
        const card = m.page.getByRole("region", { name: "Proposals" }).getByRole("listitem").filter({ hasText: words });
        if (await card.getByRole("button", { name: "Vote yes" }).count()) { await card.getByRole("button", { name: "Vote yes" }).click(); await settle(m); }
      }
    }
    await open(dana, `/tickles/${st.id}`);
    const canon = dana.page.getByRole("region", { name: "Canon" });
    await canon.getByText("In the third spring the north field asked us for rain.").waitFor();
    await press(dana, "More for entry 1");
    await canon.getByText(`Version 1: ${FIRST}`).waitFor();
    await canon.getByText("Dry years").click();
    await canon.getByText("No rain came, and the field fell silent.").waitFor();
  });
  await step("tickles: a member who voted can change the vote, and a proposal can be withdrawn", async () => {
    await open(bea, `/tickles/${st.id}`);
    await propose(bea, "Then the river answered.");
    await bea.page.getByRole("listitem").filter({ hasText: "Then the river answered." }).getByRole("button", { name: "Vote no" }).click();
    await settle(bea);
    await bea.page.getByRole("button", { name: "You voted no" }).click();
    await settle(bea);
    await confirm(bea, "Withdraw", "Withdraw", undefined, bea.page.getByRole("listitem").filter({ hasText: "Then the river answered." }));
    await sees(bea, /Nothing is waiting for votes/);
  });
  await step("tickles: an outsider does not find the group's tickle", () => outsiderSees(oskar, ["/tickles", `/tickles/${st.id}`], [PRIVATE, "The fields remember", FIRST], [st.id]));
  await step("tickles: a public one with a reality meter: ratings, evidence, and an outsider who may propose but not vote", async () => {
    st.pub = await create("Are living bridges becoming real", "Roots trained into bridges.", "Is sci-fi becoming real?", true);
    for (const [m, n] of [[ada, 40], [bea, 60]]) {
      await open(m, `/tickles/${st.pub}`);
      await m.page.getByLabel(/^How close to real is this/).fill(String(n));
      await press(m, "Submit my rating");
      await settle(m);
    }
    await sees(bea, /Members put it at 50 out of 100 \(2 ratings\)/);
    await bea.page.getByText("Cite a link", { exact: true }).click();
    const f = bea.page.getByRole("form", { name: "Cite a link" });
    await f.getByLabel("Web address").fill("https://news.example.org/root-bridges");
    await f.getByLabel("What it shows").fill("Root bridges carry fifty people");
    await press(bea, "Add link", f);
    await sees(bea, "Root bridges carry fifty people");
    await open(ada, `/tickles/${st.pub}`);
    await press(ada, "Holds up");
    await sees(ada, /1 say it holds up/);
    await open(oskar, "/tickles");
    await press(oskar, "Are living bridges becoming real", oskar.page, "link");
    await oskar.page.waitForURL(/\/tickles\/[^/]+$/);
    await propose(oskar, "By 2040 a city grows its first footbridge.");
    check(!(await oskar.page.getByRole("button", { name: /^Vote / }).count()), "an outsider can vote");
    check(!(await text(oskar)).includes("Manage this tickle"), "an outsider can manage it");
  });
  await step("tickles: ada reports oskar's proposal, staff sees the report, ada removes the proposal", async () => {
    await open(ada, `/tickles/${st.pub}`);
    await press(ada, "Report this proposal");
    const f = ada.page.getByRole("form", { name: "Report this proposal" });
    await f.getByLabel("Details (optional)").fill("Off topic for this group.");
    await press(ada, "Send report", f);
    await sees(ada, "Reported. Moderators will look.");
    await open(stella, "/moderation");
    await sees(stella, /Off topic for this group|tickle/i);
    await open(ada, `/tickles/${st.pub}`);
    await confirm(ada, "Remove", "Remove", undefined, ada.page.getByRole("listitem").filter({ hasText: "By 2040 a city grows" }));
    await sees(ada, /Nothing is waiting for votes/);
  });
  await step("tickles: archived, it can be read but not added to", async () => {
    await open(ada, `/tickles/${st.pub}`);
    await ada.page.getByText("Manage this tickle", { exact: true }).click();
    await press(ada, "Archive (read only)");
    await sees(ada, /Archived: it can be read/);
    await open(oskar, `/tickles/${st.pub}`);
    check(!(await oskar.page.getByRole("form", { name: "Propose an addition" }).count()), "an archived tickle takes proposals");
  });
  await step("tickles: nothing sticks out at 390", () => fits(ada, ["/tickles", `/tickles/${st.id}`, `/tickles/${st.pub}`]));
}
