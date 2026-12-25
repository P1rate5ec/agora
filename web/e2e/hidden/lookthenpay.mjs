// lookthenpay: ada lists a small CSV, bea asks for it, ada hands it over encrypted, bea pays, the claims are checked,
// bea downloads it: byte for byte the same file.
import { check, download, expectStatus, fits, helper, open, outsiderSees, press, sees, settle, step } from "./lib.mjs";
import { cardPaid } from "./escrow.mjs";

const CSV = Buffer.from("site,date,moisture,ph\nA7,2026-05-01,0.31,6.4\nA8,2026-05-01,0.28,6.9\nB1,2026-05-02,0.35,7.1\nB2,2026-05-02,0.30,6.6\n");
const file = (buffer) => ({ name: "soil-moisture.csv", mimeType: "text/csv", buffer });
const last = (m) => decodeURIComponent(new URL(m.page.url()).pathname.split("/").pop());

export default async function lookthenpay({ ada, bea, dana, oskar }) {
  const st = {};
  await step("lookthenpay: ada lists a CSV with claims her file keeps", async () => {
    await open(ada, "/look-then-pay/new");
    const f = ada.page.getByRole("form", { name: "New listing" });
    await f.locator("#ltp-file").setInputFiles(file(CSV));
    await sees(ada, /4 rows, 4 columns/, f);
    await f.getByLabel("Title").fill("Soil moisture, four plots");
    await f.getByLabel(/^What is in it/).fill("Hand-measured moisture and pH of four plots.");
    await f.getByLabel("What a buyer may do with it").fill("Use it in your own research.");
    await f.getByRole("group", { name: "Suggested claims" }).getByRole("button").first().click();
    await press(ada, "Write a claim", f);
    await f.getByLabel("Number of rows").fill("4");
    await press(ada, "Add this claim", f);
    await f.locator("#ltp-price").fill("25.00");
    await f.getByLabel(/I have the right to sell/).check();
    await press(ada, "Put it on the market", f);
    await ada.page.waitForURL((u) => /\/look-then-pay\/[^/]+$/.test(u.pathname) && !u.pathname.endsWith("/new"));
    st.listing = last(ada);
    await sees(ada, "Members can find and buy this file.");
  });
  await step("lookthenpay: bea finds it and asks for the file", async () => {
    await open(bea, "/look-then-pay");
    await press(bea, "Soil moisture, four plots", bea.page, "link");
    await press(bea, "Ask for the file");
    await bea.page.waitForURL(/\/purchases\//);
    st.purchase = last(bea);
    await sees(bea, "Waiting for Ada Quill");
  });
  await step("lookthenpay: a changed file is refused on ada's device, the listed one is handed over encrypted", async () => {
    await open(ada, `/look-then-pay/purchases/${st.purchase}`);
    await ada.page.locator("#ltp-give").setInputFiles(file(Buffer.concat([CSV, Buffer.from("C1,2026-05-03,0.4,6.0\n")])));
    await press(ada, "Encrypt and hand over");
    await sees(ada, /This is not the file you listed/);
    await ada.page.locator("#ltp-give").setInputFiles(file(CSV));
    await press(ada, /^(Encrypt and hand over|Try again)$/);
    await sees(ada, "Waiting for Bea Marsh to pay");
    await ada.page.getByRole("link", { name: "Set it up on the Deal Card" }).click();
    await press(ada, "Set up payouts");
    await ada.page.getByRole("link", { name: "Continue at the payment partner" }).waitFor();
  });
  await step("lookthenpay: bea pays by card, checks the claims and downloads exactly ada's file", async () => {
    await open(bea, `/look-then-pay/purchases/${st.purchase}`);
    await press(bea, /^Pay .*25\.00/);
    await press(bea, /^Yes, pay .*25\.00/);
    await bea.page.getByRole("link", { name: "Open the payment page" }).waitFor();
    const [[deal]] = JSON.parse(helper("sql", `SELECT deal_id FROM lookthenpay_purchases WHERE id = '${st.purchase}'`));
    await cardPaid(deal);
    await sees(bea, "Ready to check");
    await press(bea, "Check the claims");
    await press(bea, "Check and settle");
    await bea.page.getByText("Every claim passed. The file is yours").waitFor({ timeout: 120000 });
    const got = await download(bea, () => press(bea, "Download the file"));
    check(got.name === "soil-moisture.csv", `file name ${got.name}`);
    check(got.bytes.equals(CSV), "the downloaded file differs from the listed one");
    await sees(bea, /exactly the file that was checked/);
    await settle(bea);
    await open(ada, `/look-then-pay/purchases/${st.purchase}`);
    await sees(ada, "Sold");
  });
  await step("lookthenpay: a stranger sees the listing, never the sale", async () => {
    await open(oskar, `/look-then-pay/${st.listing}`);
    await sees(oskar, "Soil moisture, four plots");
    await outsiderSees(oskar, [`/look-then-pay/${st.listing}`, `/look-then-pay/purchases/${st.purchase}`, "/look-then-pay?tab=buying", "/look-then-pay?tab=selling"],
      ["Bea Marsh", bea.id, "A7,2026"], [`/purchases/${st.purchase}`]);
  });
  await step("lookthenpay: ada takes it off the market; dana does not find it any more", async () => {
    await open(ada, `/look-then-pay/${st.listing}`);
    await press(ada, "Take off the market");
    await press(ada, "Take it off");
    await sees(ada, "List it again");
    expectStatus(dana, 404, `/listings/${st.listing}`);
    await open(dana, `/look-then-pay/${st.listing}`);
    await sees(dana, "This listing is not here");
  });
  await step("lookthenpay: nothing sticks out at 390", () => fits(ada, ["/look-then-pay", "/look-then-pay/new", `/look-then-pay/${st.listing}`, `/look-then-pay/purchases/${st.purchase}`]));
}
