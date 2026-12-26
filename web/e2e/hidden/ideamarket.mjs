// ideamarket: ada seals and posts an idea, bea offers to build it, they change the terms, both sign, the idea opens to
// bea, and the one-off payment gets its Deal Card.
import { check, fits, isOn, open, outsiderSees, press, sees, settle, step, text } from "./lib.mjs";

const SECRET = "Bury ceramic capillary plugs at three depths and read the potential drop between them every hour.";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function ideamarket({ ada, bea, oskar }) {
  const st = {};
  await step("ideamarket: ada posts an idea; its teaser may not repeat the sealed text unnoticed", async () => {
    await open(ada, "/idea-market/new");
    const f = ada.page.getByRole("form", { name: "New idea" });
    await f.getByLabel("Title").fill("Cheap drought early warning");
    await f.getByLabel("Teaser (public)").fill("Bury ceramic capillary plugs at three depths and warn farmers early.");
    await f.getByLabel("Fields, separated by commas").fill("Ecology, Soil science");
    await f.getByLabel("Full idea (sealed)").fill(SECRET);
    await f.locator("#id-pct, [id$=-pct]").first().fill("5").catch(() => {});
    await f.getByLabel(/^One-off payment/).first().fill("50.00");
    await sees(ada, "Seal and keep private");  // nothing is public unless she says so
    await f.getByLabel(/^Post it on the Idea Market/).check();
    await press(ada, "Seal and post", f);
    await sees(ada, "Read the note about patents and tick the box first.");
    await f.getByRole("checkbox", { name: /I have read this/ }).check();
    await press(ada, "Seal and post", f);
    await sees(ada, /public part repeats words of your sealed idea/);
    await f.getByLabel("Teaser (public)").fill("A sensor that costs less than a meal and warns farmers a week before a dry spell bites.");
    await press(ada, "Seal and post", f);
    await ada.page.waitForURL((u) => /\/idea-market\/[^/]+$/.test(u.pathname) && !u.pathname.endsWith("/new"));
    st.idea = last(ada);
    await sees(ada, SECRET);
  });
  await step("ideamarket: bea reads only the teaser, scores it and offers to build it", async () => {
    await open(bea, "/idea-market");
    await press(bea, "Cheap drought early warning", bea.page, "link");
    await sees(bea, /^Sealed. It is opened/);
    check(!(await text(bea)).includes("ceramic capillary"), "bea reads the sealed text before signing");
    const s = bea.page.getByRole("form", { name: "Score this idea" });
    for (const k of ["Novelty", "Specificity", "Feasibility"]) await s.getByRole("radiogroup", { name: k }).or(s.getByRole("group", { name: k })).first().getByText("4", { exact: true }).click();
    await press(bea, "Send score", s);
    await sees(bea, "Score sent");
    await bea.page.getByLabel("What you would bring").fill("Two field seasons and a workshop for ceramics.");
    await press(bea, "I can build this");
    await bea.page.waitForURL(/\/idea-market\/matches\//);
    st.match = last(bea);
    await sees(bea, /Waiting for Ada Quill/);
  });
  await step("ideamarket: ada says yes, bea suggests other terms, both sign the same text", async () => {
    await open(ada, `/idea-market/matches/${st.match}`);
    await sees(ada, "Two field seasons and a workshop for ceramics.");
    await press(ada, "Yes, go on to the agreement");
    await open(bea, `/idea-market/matches/${st.match}`);
    await press(bea, "Suggest other terms");
    const t = bea.page.getByRole("form", { name: "Suggest other terms" });
    await t.getByLabel(/^One-off payment/).first().fill("40.00");
    await press(bea, "Send these terms", t);
    await sees(bea, /40\.00/);
    for (const m of [bea, ada]) {
      await open(m, `/idea-market/matches/${st.match}`);
      await m.page.getByLabel("I have read this text and agree to it.").check();
      await press(m, "Sign the agreement");
      await press(m, "Sign");
      await settle(m);
    }
    await sees(ada, "Both of you have signed");
  });
  await step("ideamarket: the idea opens to bea, and ada sees that it was read", async () => {
    await open(bea, `/idea-market/${st.idea}`);
    await sees(bea, SECRET);
    await open(ada, `/idea-market/matches/${st.match}`);
    await sees(ada, /1 time/);
  });
  if (isOn("escrow")) await step("ideamarket: the one-off payment gets a Deal Card with the signed amount", async () => {
    await open(bea, `/idea-market/matches/${st.match}`);
    await press(bea, "Open a Deal Card");
    await press(bea, "Open the Deal Card", bea.page, "link");
    await bea.page.waitForURL(/\/escrow\//);
    await sees(bea, /40\.00/);
    await sees(bea, "Read the terms and sign");
  });
  await step("ideamarket: an outsider sees no sealed text, no match, no payment", () =>
    outsiderSees(oskar, ["/idea-market", `/idea-market/${st.idea}`, `/idea-market/matches/${st.match}`, "/idea-market?tab=matches"], ["ceramic capillary", "workshop for ceramics", bea.id], [`/matches/${st.match}`, `/ideas/${st.idea}`]));
  await step("ideamarket: nothing sticks out at 390", () => fits(ada, ["/idea-market", "/idea-market/new", `/idea-market/${st.idea}`, `/idea-market/matches/${st.match}`]));
}
