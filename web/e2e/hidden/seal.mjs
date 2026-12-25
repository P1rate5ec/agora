// seal: seal a file, download the proof, check it in the browser, a changed file fails; a text with a self-kept code;
// a stored file that opens when bea and dana approve.
import { check, choose, confirm, download, fits, giveFile, open, outsiderSees, press, sees, settle, sheet, step, tab } from "./lib.mjs";

const PLAN = "Trial plan: irrigate block C at half rate from day 12.\n", TEXT = "Mycelium mats could hold a slope after a fire.";
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function seal({ ada, bea, dana, oskar }) {
  const st = {};
  const form = () => ada.page.getByRole("form", { name: "New seal" });
  const verify = async (m, proof, body) => {
    await open(m, "/seals");
    await tab(m, "Check a file");
    await giveFile(m, "1. Proof file", "proof.json", proof);
    await sees(m, "read");
    await giveFile(m, "2. The original file", "plan.txt", body);
    await m.page.getByRole("status", { name: "Result" }).or(m.page.getByLabel("Result")).first().waitFor();
  };
  await step("seal: ada seals a file and downloads the proof", async () => {
    await open(ada, "/seals");
    await tab(ada, "New");
    await giveFile(ada, "File", "trial-plan.txt", PLAN, form());
    await sees(ada, "fingerprint ready");
    await form().getByLabel("Name", { exact: true }).fill("Trial plan block C");
    await press(ada, "Seal it", form());
    await ada.page.waitForURL(/\/seals\/[^/]+$/);
    st.seal = last(ada);
    st.proof = (await download(ada, () => press(ada, "Download the proof"))).bytes;
    check(!st.proof.toString().includes("irrigate"), "the proof holds the content");
  });
  await step("seal: anyone with the proof and the file can check it in the browser", async () => {
    await verify(bea, st.proof, PLAN);
    await sees(bea, "The file matches the seal");
  });
  await step("seal: a changed file fails, and a changed proof fails", async () => {
    await verify(bea, st.proof, PLAN.replace("half", "full"));
    await sees(bea, "This does not check out");
    const p = JSON.parse(st.proof.toString());
    const swap = (o) => { for (const k of Object.keys(o)) { if (typeof o[k] === "string" && /^20\d\d-/.test(o[k])) o[k] = o[k].replace(/^20\d\d/, "2019"); else if (o[k] && typeof o[k] === "object") swap(o[k]); } };
    swap(p);
    await verify(bea, JSON.stringify(p), PLAN);
    await sees(bea, "This does not check out");
  });
  await step("seal: ada checks a file on the seal's own page", async () => {
    await open(ada, `/seals/${st.seal}`);
    await press(ada, "Check a file");
    const s = sheet(ada, "Check a file against this seal");
    await giveFile(ada, "File", "trial-plan.txt", PLAN, s);
    await s.getByText("The file matches the seal").waitFor();
  });
  await step("seal: a text whose secret code only ada keeps", async () => {
    await open(ada, "/seals");
    await tab(ada, "New");
    await form().getByRole("radio", { name: /A short text/ }).check();
    await form().getByLabel("Text", { exact: true }).fill(TEXT);
    await form().getByLabel("Name", { exact: true }).fill("Slope idea");
    await form().getByRole("radio", { name: /Only I keep it/ }).check();
    await press(ada, "Seal it", form());
    const d = await download(ada, () => press(ada, "Download proof and code"));
    await press(ada, "I saved it, continue");
    await ada.page.waitForURL(/\/seals\/[^/]+$/);
    st.idea = last(ada);
    await verify(ada, d.bytes, TEXT);
    await sees(ada, "The file matches the seal");
  });
  await step("seal: a stored file opens for dana only after bea and dana approve", async () => {
    await open(ada, "/seals");
    await tab(ada, "New");
    await giveFile(ada, "File", "result.txt", "Block C yielded more.\n", form());
    await sees(ada, "fingerprint ready");
    await form().getByLabel("Name", { exact: true }).fill("Result of block C");
    await form().getByLabel(/Keep the content with Agora/).check();
    await form().getByRole("radio", { name: /When certain people approve/ }).check();
    for (const m of [bea, dana]) await choose(ada, form().getByRole("combobox", { name: "Who has to approve" }), m.name);
    await press(ada, "Seal it", form());
    await ada.page.waitForURL(/\/seals\/[^/]+$/);
    st.stored = last(ada);
    await open(bea, "/seals");
    await tab(bea, /For me/);
    await press(bea, "Result of block C", bea.page, "link");
    check(!(await bea.page.getByRole("button", { name: "Download the content" }).count()), "it opens before anyone approved");
    await confirm(bea, "Approve opening", "Approve");
    await open(dana, `/seals/${st.stored}`);
    await confirm(dana, "Approve opening", "Approve");
    await sees(dana, "Open");
    const d = await download(dana, () => press(dana, "Download the content"));
    check(d.bytes.toString() === "Block C yielded more.\n" && d.name === "result.txt", `dana got ${d.name}: ${d.bytes}`);
  });
  await step("seal: an outsider sees no seal of ada's", () => outsiderSees(oskar, ["/seals", `/seals/${st.seal}`, `/seals/${st.stored}`], ["Trial plan block C", "Result of block C", "Block C yielded"], [st.seal, st.stored]));
  await step("seal: ada erases a seal; the proof she saved still works", async () => {
    await open(ada, `/seals/${st.seal}`);
    await confirm(ada, "Erase", "Erase for good");
    await ada.page.waitForURL(/\/seals$/);
    await settle(ada);
    await verify(ada, st.proof, PLAN);
    await sees(ada, "The file matches the seal");
  });
  await step("seal: nothing sticks out at 390", async () => { await fits(ada, ["/seals", `/seals/${st.stored}`, `/seals/${st.idea}`]); });
}
