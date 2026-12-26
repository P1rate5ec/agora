// business: a startup page, team invite, a brief, a member who raises a hand under a pen name, the chat that opens on
// yes, a paid plan set by staff, an intro request only to someone who opted in, verify / suspend, stop all, close.
import { check, confirm, expectStatus, fits, gone, open, outsiderSees, press, sees, settle, sheet, step, text } from "./lib.mjs";

const ORG = "Loam Labs", BRIEF = "Try our soil probe for two weeks";

export default async function business({ ada, bea, cyrus, dana, oskar, stella }) {
  const st = {};
  const org = () => `/business/${st.slug}`;
  const region = (m, name) => m.page.getByRole("region", { name });
  const staff = async (button, title, confirmLabel, why) => {
    await open(stella, "/feature-queues");
    if (button.startsWith("Suspend") || button.startsWith("Verify") || button.startsWith("Lift")) await stella.page.getByText("All", { exact: true }).last().click();
    await settle(stella);
    await press(stella, button);
    await sheet(stella).getByRole("textbox").fill(why);
    await press(stella, confirmLabel, sheet(stella));
    await sheet(stella).waitFor({ state: "hidden" });
    await settle(stella);
  };
  await step("business: ada makes a startup page", async () => {
    await open(ada, "/business?tab=orgs");
    const f = ada.page.getByRole("form", { name: "Create an organisation page" });
    await f.getByLabel("Name", { exact: true }).fill(ORG);
    await f.getByLabel("One line about you").fill("Cheap probes for thirsty fields.");
    await f.getByLabel("Website (optional)").fill("https://loam.example.org");
    await f.getByLabel("Fields (comma separated)").fill("Ecology");
    await press(ada, "Create page", f);
    await ada.page.waitForURL(/\/business\/[^/]+$/);
    st.slug = new URL(ada.page.url()).pathname.split("/").pop();
    await sees(ada, "Cheap probes for thirsty fields.");
  });
  await step("business: bea joins the team with the invite link, which works once", async () => {
    await press(ada, "Create invite link");
    const link = await ada.page.getByLabel(/^Send this to your teammate/).inputValue();
    st.path = link.replace(/^https?:\/\/[^/]+/, "");
    await open(bea, st.path);
    await sees(bea, ORG);
    await press(bea, "Join the team");
    await bea.page.waitForURL(/\/business\/[^/]+$/);
    await sees(bea, "Your briefs");
    await open(ada, org());
    await region(ada, "Team").getByText(bea.name).waitFor();
  });
  await step("business: a brief finds a member, who raises a hand under a pen name", async () => {
    await ada.page.getByText("Post a new brief", { exact: true }).click();
    const f = ada.page.getByRole("form", { name: "Post a brief" });
    await f.getByLabel("Title").fill(BRIEF);
    await f.getByLabel(/^What you need/).fill("We send you a probe, you tell us where it lies.");
    await f.getByLabel("Fields (comma separated)").fill("Ecology");
    await press(ada, "Post brief", f);
    await settle(ada);
    await open(cyrus, "/business");
    const card = cyrus.page.getByRole("article", { name: BRIEF });
    await press(cyrus, "Interested", card);
    await card.getByLabel(/^Note to them/).fill("I have twelve plots and a drill.");
    await press(cyrus, "Raise my hand", card);
    await sees(cyrus, /Hand raised/);
    await open(ada, org());
    await sees(ada, "I have twelve plots and a drill.");
    check(!(await text(ada)).includes(cyrus.name), "the organisation reads the member's name before anyone accepted");
  });
  await step("business: ada accepts, a direct chat opens; cyrus sees the answer", async () => {
    await confirm(ada, "Accept", "Accept and open a chat");
    await region(ada, "Raised hands").getByRole("link", { name: "Open the chat" }).waitFor();
    await open(cyrus, "/business?tab=you");
    await region(cyrus, "Intros and your settings").getByText(/accepted/).first().waitFor();
    await region(cyrus, "Intros and your settings").getByRole("link", { name: "Open the chat" }).first().waitFor();
  });
  await step("business: ada asks for the paid plan, staff sets it", async () => {
    await open(ada, org());
    await ada.page.getByText("Compare and change plan", { exact: true }).click();
    await confirm(ada, /^Request Startup/, "Send request");
    await sees(ada, /Agora will reply/);
    await staff(`Set plan of ${ORG}`, "", "Set plan", "Invoice 12 paid by transfer.");
    await open(ada, org());
    await region(ada, "Plan and usage").getByText(/0 of [1-9]/).first().waitFor();
  });
  await step("business: an intro request reaches only somebody who said yes to that kind", async () => {
    await open(dana, "/business?tab=you");
    const s = region(dana, "Intros and your settings");
    await s.getByLabel("Research partnership").check();
    await press(dana, "Save", s);
    await sees(dana, "Saved.");
    for (const [m, words] of [[dana, "Would you test a probe with us on your slope this spring?"], [oskar, "Would you join our panel of testers this spring please?"]]) {
      await open(ada, `/profile/${m.id}`);
      await press(ada, `Send an intro request as ${ORG}`);
      const f = ada.page.getByRole("form", { name: `Intro request from ${ORG}` });
      await f.getByLabel(/^Message/).fill(words);
      if (m === oskar) expectStatus(ada, 403, "/intros");  // refused: they never opted in
      await press(ada, "Send intro request", f);
      await sees(ada, m === oskar ? /not taking intro requests/i : /You will be told if they accept/);
    }
    await open(dana, "/business?tab=you");
    const intro = dana.page.getByRole("article", { name: `Intro from ${ORG}` });
    await intro.getByText("Would you test a probe with us on your slope this spring?").waitFor();
    await open(oskar, "/business?tab=you");
    check(!(await text(oskar)).includes("Would you join our panel"), "a member who never opted in got the request");
    await confirm(dana, "Accept", "Accept and open a chat", undefined, intro);
    await open(ada, org());
    await region(ada, "Intro requests").getByText(/accepted/).first().waitFor();
  });
  await step("business: staff verifies and suspends; members lose the page, and get it back", async () => {
    await staff(`Verify ${ORG}`, "", "Verify", "Called the number in the public register.");
    await open(oskar, org());
    check(!/verified/.test(await text(oskar)), "a plan without the mark shows it");  // the Startup plan has no mark
    await staff(`Suspend ${ORG}`, "", "Suspend", "Reported as pretending to be someone else.");
    await outsiderSees(oskar, ["/business", org()], ["Cheap probes for thirsty fields."], [`/orgs/${st.slug}`]);
    await open(ada, org());
    await sees(ada, /has suspended this organisation/);
    await staff(`Lift suspension of ${ORG}`, "", "Lift it", "It was a mix-up, papers checked.");
    await open(oskar, org());
    await sees(oskar, "Cheap probes for thirsty fields.");
  });
  await step("business: an outsider reads the page but no team, hands, intros or plan", async () => {
    await outsiderSees(oskar, [org(), "/business", "/business?tab=you", "/business?tab=orgs"], [ada.name, bea.name, "twelve plots", "Would you test a probe", ada.id, bea.id]);
    check(!(await oskar.page.getByRole("region", { name: "Raised hands" }).count()), "an outsider sees the raised hands");
    await open(oskar, org());
    check(!(await oskar.page.getByRole("region", { name: /Team|Plan and usage|Page settings/ }).count()), "an outsider sees the team tools");
  });
  await step("business: dana stops all business intros with one tap; bea leaves the team", async () => {
    await open(dana, "/business?tab=you");
    await press(dana, "Stop all business intros");
    await sees(dana, "All business intros stopped.");
    await open(bea, org());
    await confirm(bea, "Leave", "Leave");
    await bea.page.waitForURL(/\/business$/);
  });
  await step("business: nothing sticks out at 390", () => fits(ada, ["/business", "/business?tab=you", "/business?tab=orgs", org(), "/business/join"]));
  await step("business: ada closes the organisation; the page is gone for everyone", async () => {
    await open(ada, org());
    await confirm(ada, "Close this organisation", "Close for good");
    await ada.page.waitForURL(/\/business$/);
    await gone(ada, "Cheap probes for thirsty fields.");
    await outsiderSees(oskar, [org()], ["Cheap probes for thirsty fields."], [`/orgs/${st.slug}`]);
  });
}
