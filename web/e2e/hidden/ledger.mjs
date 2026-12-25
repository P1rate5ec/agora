// ledger: work logged and confirmed by others, an objection and its correction, the CRediT statement as files, and an
// agreement that counts once every member has signed; one change of a word needs every signature again.
import { check, choose, confirm, download, fits, open, outsiderSees, press, sees, settle, sheet, step, tab } from "./lib.mjs";

const PAPER = "Drought paper", WORK = "Wrote the analysis scripts for the drought model.";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function ledger({ ada, bea, dana, oskar, group }) {
  const st = {};
  const home = `/ledger?group=${group.id}`;
  await step("ledger: ada logs work, bea confirms it", async () => {
    await open(ada, home);
    await press(ada, "Add work");
    const s = sheet(ada, "Add work");
    await s.getByLabel("Its name").fill(PAPER);
    await choose(ada, s.getByRole("combobox", { name: "Kind of work" }), /code/i);
    await s.getByLabel("What did you do?").fill(WORK);
    await s.getByLabel(/^Links/).fill("https://code.example.org/drought/1");
    await press(ada, "Add to the ledger", s);
    await sees(ada, "Nobody has confirmed it yet");
    await open(bea, home);
    await press(bea, "Confirm");
    await sees(bea, "Confirmed by Bea Marsh");
  });
  await step("ledger: dana objects, ada corrects the entry, dana confirms the correction", async () => {
    await open(dana, home);
    await confirm(dana, "Object", "Object", "The plots were mine.");
    await open(ada, home);
    await sees(ada, "The plots were mine.");
    await press(ada, "Correct");
    const s = sheet(ada, "Correct your entry");
    await s.getByLabel("What did you do?").fill(`${WORK} Dana Holt made the plots.`);
    await press(ada, "Save correction", s);
    await sees(ada, "Replaced by a correction");
    await open(dana, home);
    await press(dana, "Confirm");
    await sees(dana, "Confirmed by Dana Holt");
  });
  await step("ledger: bea logs her part, and the CRediT statement downloads in three formats", async () => {
    await open(bea, home);
    await press(bea, "Add work");
    const s = sheet(bea, "Add work");
    await choose(bea, s.getByRole("combobox", { name: "Kind of work" }), /writing/i);
    await s.getByLabel("What did you do?").fill("Wrote the first draft.");
    await press(bea, "Add to the ledger", s);
    await settle(bea);
    await open(ada, home);
    await ada.page.getByRole("listitem").filter({ hasText: "Wrote the first draft." }).getByRole("button", { name: "Confirm" }).click();
    await settle(ada);
    await tab(ada, "Credit");
    await sees(ada, "Contributor statement");
    for (const [label, want] of [["Download: Text", /Ada Quill/], ["Download: Data (JSON)", /"/], ["Download: For journals (JATS XML)", /<.*(contrib|role)/s]]) {
      const d = await download(ada, () => press(ada, label));
      check(want.test(d.bytes.toString()), `${label} holds ${d.bytes.toString().slice(0, 120)}`);
      if (label.includes("Text")) check(/Bea Marsh/.test(d.bytes.toString()), "bea is not in the statement");
    }
  });
  await step("ledger: an agreement is written, sent back once, and signed by everyone", async () => {
    await open(ada, home);
    await tab(ada, "Agreements");
    await press(ada, "New agreement");
    const f = ada.page.getByRole("form", { name: "New agreement" });
    await f.getByLabel("Name").fill("Our drought paper");
    await press(ada, "Start writing", f);
    await ada.page.waitForURL(/\/ledger\/agreements\//);
    st.a = last(ada);
    const edit = async (words) => {
      await press(ada, "Edit the draft");
      const e = ada.page.getByRole("form", { name: "Edit the draft" });
      await e.getByRole("textbox").nth(1).fill(words);
      await press(ada, "Save draft", e);
      await confirm(ada, "Ask everyone to sign", "Ask everyone");
    };
    await edit("We write one paper about drought.");
    await open(bea, `/ledger/agreements/${st.a}`);
    await confirm(bea, "Ask for changes", "Send back", "Name the journal.");
    await open(ada, `/ledger/agreements/${st.a}`);
    await sees(ada, /Name the journal\./);
    await edit("We write one paper about drought for the soil journal.");
    for (const m of [ada, bea, dana]) {
      await open(m, `/ledger/agreements/${st.a}`);
      await sees(m, "We write one paper about drought for the soil journal.");
      await m.page.getByLabel(/I read version 1/).check();
      await press(m, "Sign");
      await settle(m);
    }
    await sees(dana, "Signed by everyone");
    const d = await download(dana, () => press(dana, "Download a copy"));
    check(/soil journal/.test(d.bytes.toString()) && /Bea Marsh/.test(d.bytes.toString()), "the copy misses the text or a signature");
  });
  await step("ledger: a new version shows what changed and does not replace the signed one yet", async () => {
    await open(bea, `/ledger/agreements/${st.a}`);
    await confirm(bea, "Start a new version", "Start", "Two papers instead of one");
    await sees(bea, "What changed");
    await sees(bea, /a new version is being written/);
  });
  await step("ledger: an outsider sees none of it", () => outsiderSees(oskar, [home, "/ledger", `/ledger/agreements/${st.a}`], [PAPER, WORK, "Our drought paper", "soil journal"], [st.a]));
  await step("ledger: nothing sticks out at 390", () => fits(ada, [home, `/ledger/agreements/${st.a}`]));
}
