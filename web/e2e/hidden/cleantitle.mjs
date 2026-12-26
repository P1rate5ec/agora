// cleantitle: a title built from a non-commercial source: selling it is a conflict, research is not; the report says
// when it is out of date, can be checked again and downloaded, and belongs to the person who asked.
import { check, choose, confirm, download, fits, open, outsiderSees, press, sees, sheet, step, text } from "./lib.mjs";
import { sharedTitle } from "./ipregistry.mjs";

const NAME = "Valley model inputs";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function cleantitle(w) {
  const { ada, bea, oskar } = w;
  const st = {};
  const add = async (name, licence) => {
    await open(ada, `/ip-registry/titles/${st.title}`);
    await press(ada, "Add a source");
    const s = sheet(ada, "Add a source");
    await s.getByLabel("Name", { exact: true }).fill(name);
    await choose(ada, s.getByRole("combobox", { name: "Its licence" }), licence);
    await press(ada, "Add source", s);
    await sees(ada, "Source added.");
  };
  const ask = async (use) => {
    const f = ada.page.getByRole("form", { name: "Check an item" });
    await f.getByRole("radio", { name: use }).check();
    await press(ada, "Check", f);
    await ada.page.waitForURL(/\/clean-title\/[^?]+$/);
    await sees(ada, "What it was declared to be built from");
    return last(ada);
  };
  await step("cleantitle: commercial use of a title with a non-commercial source is a conflict", async () => {
    st.title = await sharedTitle(w, NAME, "valley,1,2,3\n");
    await add("Weather archive", "Creative Commons, not commercial");
    await press(ada, "Check the sources", ada.page, "link");
    await ada.page.waitForURL(/\/clean-title\?item=/);
    st.report = await ask(/Use it commercially/);
    await sees(ada, "Conflict");
    await sees(ada, "Weather archive");
  });
  await step("cleantitle: the same title for research is not a conflict", async () => {
    await open(ada, `/clean-title?item=${st.title}`);
    st.research = await ask(/Use it for research/);
    check(!/ Conflict /.test(await text(ada)), "research use is called a conflict");
  });
  await step("cleantitle: a new source makes the report out of date; ada checks again and downloads it", async () => {
    await add("Station list", "No conditions (CC0)");
    await open(ada, `/clean-title/${st.report}`);
    await sees(ada, "Out of date");
    await press(ada, "Check again");
    await press(ada, "Check", ada.page.getByRole("form", { name: "Check an item" }));
    await ada.page.waitForURL((u) => /\/clean-title\/[^/]+$/.test(u.pathname) && !u.pathname.endsWith(st.report));
    await sees(ada, "Station list");
    st.again = last(ada);
    const d = await download(ada, () => press(ada, "Download as text"));
    check(d.bytes.toString().includes("Station list"), "the text report misses the new source");
    await open(ada, "/clean-title");
    await sees(ada, NAME);
  });
  await step("cleantitle: the co-owner and an outsider cannot read ada's reports", async () => {
    for (const m of [bea, oskar]) await outsiderSees(m, ["/clean-title", `/clean-title/${st.report}`, `/clean-title/${st.again}`], ["Weather archive", "Station list"], [st.report, st.again]);
    await outsiderSees(oskar, [`/clean-title?item=${st.title}`], [NAME, "Weather archive"], [st.title]);
  });
  await step("cleantitle: ada deletes a report", async () => {
    await open(ada, `/clean-title/${st.research}`);
    await confirm(ada, "Delete this report", "Delete");
    await ada.page.waitForURL(/\/clean-title$/);
  });
  await step("cleantitle: nothing sticks out at 390", () => fits(ada, ["/clean-title", `/clean-title?item=${st.title}`, `/clean-title/${st.again}`]));
}
