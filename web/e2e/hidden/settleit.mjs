// settleit: ada and bea disagree. Hidden claims, one test both sign, a runner, a result, acknowledge and contest, and
// publishing only with both yeses. Then a second one with an independent runner.
import { check, choose, confirm, fits, must, open, outsiderSees, press, sees, settle, shot, step, text } from "./lib.mjs";

const TOPIC = "Mulch keeps the topsoil wetter in July", CLAIM_A = "Mulched plots hold more water.", CLAIM_B = "Mulch only shades; the water is the same.";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function settleit({ ada, bea, cyrus, oskar }) {
  const st = {};
  const page = (id) => `/settle-it/${id}`;
  const start = async (topic) => {
    await open(ada, "/settle-it");
    const f = ada.page.getByRole("form", { name: "Start a disagreement" });
    await choose(ada, f.getByRole("combobox", { name: "With" }), bea.name);
    await f.getByLabel("What do you disagree about?").fill(topic);
    await press(ada, "Send invitation", f);
    await ada.page.waitForURL(/\/settle-it\/[^/]+$/);
    return last(ada);
  };
  const claim = async (m, id, words) => {
    await open(m, page(id));
    const f = m.page.getByRole("form", { name: "Your claim" });
    await f.getByLabel("What I claim").fill(words[0]);
    await f.getByLabel("What I predict the test will show").fill(words[1]);
    await f.getByLabel("What would change my mind").fill(words[2]);
    await press(m, "Submit my claim", f);
    await settle(m);
  };
  const agreeTest = async (id) => {
    await open(ada, page(id));
    const f = ada.page.getByRole("form", { name: "Propose a test" });
    await f.getByLabel("How the test runs").fill("Six plots, half mulched, water at 10 cm every morning for two weeks.");
    await f.getByLabel("The result that would support you").fill("At least 5% more water under mulch.");
    await f.getByLabel(`The result that would support ${bea.name}`).fill("Less than 2% difference.");
    await f.getByLabel("What counts as inconclusive").fill("Anything between, or two broken sensors.");
    await press(ada, "Propose this test", f);
    for (const m of [ada, bea]) {
      await open(m, page(id));
      await confirm(m, "Sign version 1", "Sign");
    }
    await sees(bea, "The sealed test");
  };
  const accepted = async (topic) => {
    const id = await start(topic);
    await open(bea, page(id));
    await press(bea, "Accept");
    await settle(bea);
    await claim(ada, id, [CLAIM_A, "At least 5% more water.", "No difference on four of six plots."]);
    return id;
  };
  await step("settleit: ada invites bea; ada's claim stays hidden from bea until bea wrote hers", async () => {
    st.id = await accepted(TOPIC);
    await open(bea, page(st.id));
    check(!(await text(bea)).includes(CLAIM_A), "bea reads ada's claim before writing her own");
    await claim(bea, st.id, [CLAIM_B, "Less than 2% difference.", "5% or more on every plot."]);
    await sees(bea, CLAIM_A);
  });
  await step("settleit: both sign one test; it is sealed", () => agreeTest(st.id));
  await step("settleit: bea runs it, records the result; ada contests, both answer, one response each", async () => {
    await open(ada, page(st.id));
    await press(ada, "One of us");
    await press(ada, `${bea.name} runs it`);
    await settle(ada);
    await open(bea, page(st.id));
    await press(bea, "Agree");
    await settle(bea);
    await open(bea, page(st.id));
    const start2 = bea.page.getByRole("button", { name: "I will run it", exact: true });
    if (await start2.count()) { await start2.click(); await settle(bea); }
    const f = bea.page.getByRole("form", { name: "Record the result" });
    await f.getByRole("radio", { name: /Inconclusive/ }).check();
    await f.getByLabel("What you saw").fill("4% on average; one sensor failed.");
    await f.getByLabel(/^Data file/).setInputFiles({ name: "mulch.csv", mimeType: "text/csv", buffer: Buffer.from("plot,water\n1,0.31\n") });
    await press(bea, "Record result", f);
    await press(bea, "Record it", f);
    await sees(bea, "4% on average; one sensor failed.");
    await open(ada, page(st.id));
    await press(ada, "Contest it");
    await ada.page.getByLabel("Why do you contest it?").fill("The broken sensor should be left out.");
    await press(ada, "Record my objection");
    await sees(ada, "This result is contested.");
    if (await bea.page.getByRole("button", { name: "Acknowledge the result" }).count()) { await press(bea, "Acknowledge the result"); await settle(bea); }
    await open(ada, page(st.id));
    await ada.page.getByLabel(/^Add one short response/).fill("I would repeat it with new sensors.");
    await press(ada, "Post response");
    await sees(ada, "I would repeat it with new sensors.");
  });
  await step("settleit: nobody else reads it, not even by its address", () =>
    outsiderSees(oskar, ["/settle-it", page(st.id), `/settle-it/records/${st.id}`], [TOPIC, CLAIM_A, CLAIM_B, "one sensor failed"], [st.id]));
  await step("settleit: it is published only after both agree, and shows no names", async () => {
    await open(ada, page(st.id));
    await confirm(ada, "Agree to publish", "Agree");
    await sees(ada, "One of you has agreed.");
    await outsiderSees(oskar, [`/settle-it/records/${st.id}`], [CLAIM_A], [st.id]);
    await open(bea, page(st.id));
    await confirm(bea, "Agree to publish", "Agree");
    await sees(bea, "Published.");
    await open(oskar, `/settle-it/records/${st.id}`);
    await sees(oskar, CLAIM_A);
    const shown = await text(oskar);
    for (const n of [ada.name, bea.name]) check(!shown.includes(n), `the public record names ${n}`);
    await shot(oskar, "settle-public");
    await open(bea, page(st.id));
    await press(bea, "Take back my agreement");
    await settle(bea);
    await outsiderSees(oskar, [`/settle-it/records/${st.id}`], [CLAIM_A], [st.id]);
  });
  await step("settleit: a second one is run by cyrus, who has no tie to either; the side that is asked agrees first", async () => {
    st.two = await accepted("Lime raises the yield on block C");
    await claim(bea, st.two, ["Lime does nothing there.", "Same yield.", "10% more."]);
    await agreeTest(st.two);
    await open(ada, page(st.two));
    await press(ada, "Someone independent");
    await sees(ada, /Nobody independent was found/);  // by default a profile shows methods and topics only to matches
    await must(cyrus, "PATCH", "/profile/me", { visibility: { methods: "public", topics: "public" } });
    await ada.page.getByLabel("Search for a skill or field").fill("Bayesian soil fungi");
    await press(ada, "Search");
    await ada.page.getByRole("radio", { name: new RegExp(cyrus.name) }).check();
    await confirm(ada, `Propose ${cyrus.name}`, "Propose");
    await open(bea, page(st.two));
    await press(bea, "Agree");
    await settle(bea);
    await open(cyrus, "/settle-it");
    await press(cyrus, "Lime raises the yield on block C", cyrus.page, "link");
    await press(cyrus, "I will run it");
    const f = cyrus.page.getByRole("form", { name: "Record the result" });
    await f.getByRole("radio", { name: new RegExp(`Supports ${ada.name}`) }).check();
    await f.getByLabel("What you saw").fill("12% more yield.");
    await press(cyrus, "Record result", f);
    await press(cyrus, "Record it", f);
    await sees(cyrus, "12% more yield.");
    for (const m of [ada, bea]) {
      await open(m, page(st.two));
      await press(m, "Acknowledge the result");
      await settle(m);
    }
    await sees(bea, "Both sides acknowledge this result.");
  });
  await step("settleit: nothing sticks out at 390", () => fits(ada, ["/settle-it", page(st.id), page(st.two)]));
}
