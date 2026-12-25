// payments: top up through the practice payment page, statement and CSV, a split plan with custom parts, pay a share.
import { check, download, fits, gone, open, outsiderSees, press, sees, sheet, step, text, voteYes } from "./lib.mjs";

export async function topUp(m, amount, path = "/payments") {
  await open(m, path);
  await press(m, "Add money");
  await sheet(m).getByRole("textbox", { name: /amount/i }).fill(amount);
  await press(m, /^Continue with/, sheet(m));
  await m.page.waitForURL(/\/payments\/practice\//);
  await press(m, "Pretend to pay");
  await m.page.waitForURL(/\/payments\/return/);
  await sees(m, "The money is in the wallet.");
}

export default async function payments({ ada, bea, dana, oskar, group }) {
  await step("payments: ada tops up 60.00 on the practice page and sees it in the wallet", async () => {
    await topUp(ada, "60.00");
    await press(ada, "Open my wallet", ada.page, "link");
    await sees(ada, /60\.00.USD/, ada.page.getByRole("region", { name: "My wallet", exact: true }));
    await sees(ada, "1 movement");
  });
  await step("payments: giving up on the practice page charges nothing", async () => {
    await open(ada, "/payments");
    await press(ada, "Add money");
    await press(ada, /^Continue with/, sheet(ada));
    await press(ada, "Give up");
    await sees(ada, /never finished. Nothing was charged/);
    await open(ada, "/payments");
    await press(ada, "Top-ups", ada.page, "tab");
    await sees(ada, "Not completed");
    await sees(ada, "Paid");
  });
  await step("payments: the statement as CSV", async () => {
    await open(ada, "/payments");
    const f = await download(ada, () => press(ada, "Download CSV"));
    const csv = f.bytes.toString("utf8");
    check(f.name === "agora-wallet-usd.csv", `file name ${f.name}`);
    check(csv.trim().split("\n").length === 2 && /60\.00/.test(csv), `CSV: ${csv.slice(0, 300)}`);
    await press(ada, "Out", ada.page.getByRole("region", { name: "Statement" }), "radio").catch(() => press(ada, "Out"));
    await sees(ada, "Nothing matches");
  });
  await step("payments: ada starts a split plan with custom parts", async () => {
    await open(ada, `/payments?group=${group.id}`);
    await press(ada, "Split plans", ada.page, "tab");
    await press(ada, "New split plan");
    const f = ada.page.getByRole("form", { name: "New split plan" });
    await f.getByLabel("What it is for").fill("Shared microscope");
    await f.getByLabel(/^Total each month/).fill("45.00");
    await f.getByText("Custom", { exact: true }).click();
    await f.getByLabel("Part of Ada Quill, in percent").fill("50");
    await f.getByLabel("Part of Bea Marsh, in percent").fill("33.33");
    await sees(ada, /still to share out/, f);
    await f.getByLabel("Part of Dana Holt, in percent").fill("16.67");
    await sees(ada, /22\.50.USD/, f);
    await sees(ada, /charter puts money to a vote/, f);
    await press(ada, "Propose it to the group", f);
    await sees(ada, /Put to a vote/);
  });
  await step("payments: the group votes for the plan on the governance screen and it starts", async () => {
    await voteYes([ada, bea, dana], "Quill soil lab", /Shared microscope/);
    await open(ada, `/payments?group=${group.id}`);
    await press(ada, "Split plans", ada.page, "tab");
    await sees(ada, "Shared microscope", ada.page.getByRole("article", { name: "Shared microscope" }));
    await sees(ada, "Running");
  });
  await step("payments: ada asks for this month's shares; bea pays hers on the practice page", async () => {
    await press(ada, "Who has paid", ada.page, "tab");
    await press(ada, /^Ask for this month/);
    await sees(ada, /3 shares asked for/);
    await open(bea, "/payments");
    await press(bea, /^Pay my share of Shared microscope/);
    await press(bea, "Continue to the payment page", sheet(bea));
    await press(bea, "Pretend to pay");
    await sees(bea, "The money is in the wallet.");
    await press(bea, "Open the group's wallet", bea.page, "link");
    await sees(bea, "1 of 3 settled");
  });
  await step("payments: ada pays her share from her wallet, waives nobody by accident", async () => {
    await open(ada, "/payments");
    await press(ada, /^Pay my share of Shared microscope/);
    await press(ada, /^Pay 22\.50.USD from my wallet/, sheet(ada));
    await gone(ada, "Shares to pay");
    await sees(ada, /37\.50.USD/);
    await open(ada, `/payments?group=${group.id}`);
    await sees(ada, "2 of 3 settled");
    await press(ada, "Statement", ada.page, "tab");
    await sees(ada, "2 movements");
  });
  await step("payments: a member who is not an admin cannot change the plan", async () => {
    await open(dana, `/payments?group=${group.id}`);
    await press(dana, "Split plans", dana.page, "tab");
    await sees(dana, "Shared microscope");
    check(!(await dana.page.getByRole("button", { name: "Cancel plan" }).count()), "dana can cancel the plan");
    check(!/New split plan/.test(await text(dana)), "dana can add a plan");
  });
  await step("payments: an outsider sees nothing of the group's money", () =>
    outsiderSees(oskar, ["/payments", `/payments?group=${group.id}`], ["Shared microscope", "Quill soil lab", "Bea Marsh"], [`/groups/${group.id}`]));
  await step("payments: nothing sticks out at 390", () => fits(ada, ["/payments", `/payments?group=${group.id}`, "/payments?tab=pool"]));
}
