// ipregistry: a record that a contributor confirms, and a title with shares: everyone confirms, sources, terms, a
// share that changes hands with the other's yes, a dispute that is settled, export with proofs, going public.
import { check, choose, confirm, download, fits, giveFile, open, outsiderSees, press, sees, settle, sheet, step, tab, text } from "./lib.mjs";

const NAME = "Core readings 2025", DATA = "plot,depth,water\n1,10,0.31\n2,10,0.28\n";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

/** Ada and Bea each hold half of a dataset title. Used by the Clean Title walk as well. */
export async function sharedTitle({ ada, bea }, name, body) {
  await open(ada, "/ip-registry");
  await tab(ada, "Register");
  const f = ada.page.getByRole("form", { name: "Register something" });
  await f.getByRole("radio", { name: /A title with shares/ }).check();
  await f.getByLabel("Name", { exact: true }).fill(name);
  await giveFile(ada, "File", "readings.csv", body, f);
  await sees(ada, "fingerprint ready");
  await f.getByLabel(/^Why these people own it/).fill("Ada ran the plots, Bea did the lab work.");
  await choose(ada, f.getByRole("combobox", { name: "Add an owner" }), bea.name);
  await press(ada, "Split evenly", f);
  await sees(ada, "Together 100%");
  await press(ada, "Register", f);
  await ada.page.waitForURL(/\/ip-registry\/titles\//);
  return last(ada);
}

export default async function ipregistry(w) {
  const { ada, bea, dana, oskar } = w;
  const st = {};
  await step("ipregistry: ada registers a private record that names bea; the file stays in the browser", async () => {
    await open(ada, "/ip-registry");
    await tab(ada, "Register");
    const f = ada.page.getByRole("form", { name: "Register something" });
    await f.getByLabel("Name", { exact: true }).fill(NAME);
    await giveFile(ada, "File", "cores.csv", DATA, f);
    await sees(ada, "fingerprint ready");
    await f.getByLabel(/^Description/).fill("Water readings from the north plots.");
    await choose(ada, f.getByRole("combobox", { name: "Add a member" }), bea.name);
    await f.getByLabel(`What ${bea.name} did`).fill("data, analysis");
    await press(ada, "Register", f);
    await ada.page.waitForURL(/\/ip-registry\/records\//);
    st.record = last(ada);
    await sees(ada, "Asked, no answer yet");
  });
  await step("ipregistry: bea confirms being part of it, ada adds a version and downloads the proof", async () => {
    await open(bea, "/ip-registry");
    await sees(bea, /says you worked on it/);
    await press(bea, NAME, bea.page, "link");
    await press(bea, "Yes, that was me");
    await sees(bea, "Confirmed");
    await open(ada, `/ip-registry/records/${st.record}`);
    await press(ada, "Add a new version");
    const s = sheet(ada, "Add a new version");
    await giveFile(ada, "New file", "cores-2.csv", `${DATA}3,10,0.30\n`, s);
    await s.getByText("fingerprint ready").waitFor();
    await s.getByLabel(/^What is new/).fill("One more plot.");
    await press(ada, "Add version", s);
    await sees(ada, "One more plot.");
    const d = await download(ada, () => press(ada, "Download with proof"));
    check(JSON.parse(d.bytes.toString()) && d.name.endsWith("-record.json"), `the record file is ${d.name}`);
    await press(ada, "Page to print", ada.page, "link");
    await ada.page.waitForURL(/\/certificate$/);
    await sees(ada, NAME);
  });
  await step("ipregistry: a title with two owners is confirmed by both", async () => {
    st.title = await sharedTitle(w, "North plots dataset", `${DATA}north\n`);
    await sees(ada, /Waiting for Bea Marsh/);
    await open(bea, `/ip-registry/titles/${st.title}`);
    await sees(bea, /with a share of 50%/);
    await confirm(bea, "Confirm", "Confirm");
    await sees(bea, "Confirmed by everyone listed with an account");
  });
  await step("ipregistry: ada declares a source and proposes terms, bea agrees to the terms", async () => {
    await open(ada, `/ip-registry/titles/${st.title}`);
    await press(ada, "Add a source");
    const s = sheet(ada, "Add a source");
    await s.getByLabel("Name", { exact: true }).fill("Regional soil map");
    await s.getByLabel(/^Web address/).fill("https://maps.example.org/soil");
    await choose(ada, s.getByRole("combobox", { name: "Its licence" }), "Creative Commons, not commercial");
    await press(ada, "Add source", s);
    await sees(ada, "Source added.");
    await sees(ada, "Regional soil map");
    await press(ada, "Attach terms");
    const t = sheet(ada, "Terms");
    await t.getByRole("radio", { name: /Research only/ }).check();
    await press(ada, "Attach these terms", t);
    await settle(ada);
    await open(bea, `/ip-registry/titles/${st.title}`);
    if (await bea.page.getByRole("article", { name: "Proposed change" }).count()) await confirm(bea, "Agree", "Agree");
    await sees(bea, "Regional soil map");
    await bea.page.getByRole("region", { name: "Terms", exact: true }).getByText(/research/i).first().waitFor();
  });
  await step("ipregistry: ada gives 10% to dana, and it moves only after dana's yes", async () => {
    await open(ada, `/ip-registry/titles/${st.title}`);
    await press(ada, "Give my share to someone");
    const s = sheet(ada, "Give my share to someone");
    await choose(ada, s.getByRole("combobox", { name: "To whom" }), dana.name);
    await s.getByLabel("How much, in percent").fill("10");
    await press(ada, "Offer this share", s);
    await sees(ada, "Offered. Nothing moves until they agree.");
    await sees(ada, /Waiting for/);
    await open(dana, "/ip-registry");
    await sees(dana, /wants to give 10% to Dana Holt/);
    await confirm(dana, "Agree", "Agree");
    for (const m of [bea]) {
      await open(m, `/ip-registry/titles/${st.title}`);
      if (await m.page.getByRole("button", { name: "Agree", exact: true }).count()) await confirm(m, "Agree", "Agree");
    }
    await open(ada, `/ip-registry/titles/${st.title}`);
    const shares = (await ada.page.getByRole("region", { name: "Claimed shares" }).innerText()).replace(/\s+/g, " ");
    check(/40% You/.test(shares) && /50% Bea Marsh/.test(shares) && /10% Dana Holt/.test(shares), `the shares are ${shares.slice(0, 200)}`);
  });
  await step("ipregistry: bea disputes the page, everyone sees it, and she withdraws it when settled", async () => {
    await open(bea, `/ip-registry/titles/${st.title}`);
    await confirm(bea, "Dispute this page", "Dispute", "The lab work was mine alone.");
    await open(ada, `/ip-registry/titles/${st.title}`);
    await sees(ada, "Disputed");
    check(!(await ada.page.getByRole("button", { name: "Change the shares" }).count()), "the shares can be changed during a dispute");
    await confirm(bea, "Withdraw my objection", "Withdraw");
    await open(ada, `/ip-registry/titles/${st.title}`);
    check(!/Someone on this page does not agree/.test(await text(ada)), "the page still says it is disputed");
    const d = await download(ada, () => press(ada, "Download with all proofs"));
    check(JSON.parse(d.bytes.toString()), "the timeline is not JSON");
  });
  await step("ipregistry: an outsider finds nothing private", () => outsiderSees(oskar, ["/ip-registry", `/ip-registry/records/${st.record}`, `/ip-registry/titles/${st.title}`, `/ip-registry/titles/${st.title}/certificate`],
    [NAME, "North plots dataset", "Regional soil map", "north plots"], [st.record, st.title]));
  await step("ipregistry: ada makes the record public after the patent note; then the outsider can find it", async () => {
    await open(ada, `/ip-registry/records/${st.record}`);
    await press(ada, "Who can see it");
    const s = sheet(ada, "Who can see it");
    await s.getByRole("radio", { name: /Every member of Agora/ }).check();
    await press(ada, "Save", s);
    await sees(ada, /Read the note about patents/);
    await s.getByRole("checkbox").check();
    await press(ada, "Save", s);
    await settle(ada);
    await open(oskar, "/ip-registry");
    await tab(oskar, "Browse");
    await press(oskar, NAME, oskar.page, "link");
    await oskar.page.waitForURL(/\/records\//);
    await sees(oskar, "Water readings from the north plots.");
    check(!(await oskar.page.getByRole("button", { name: "Edit" }).count()), "an outsider can edit the record");
  });
  await step("ipregistry: nothing sticks out at 390", () => fits(ada, ["/ip-registry", `/ip-registry/records/${st.record}`, `/ip-registry/records/${st.record}/certificate`, `/ip-registry/titles/${st.title}`, `/ip-registry/titles/${st.title}/certificate`]));
}
