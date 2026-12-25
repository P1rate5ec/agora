// Every flow of the money screens, walked against the mock API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockPayments } from "@/lib/api/mock/payments";
import { resetFeatures, setMockFeatures } from "@/lib/api/mock/features";
import { payments } from "@/lib/api/payments";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { clearQueryCache } from "@/lib/queryCache";
import { Toaster, clearToasts } from "@/components/kit";
import { PaymentsScreen } from "../PaymentsScreen";
import { PracticeScreen, ReturnScreen } from "../CheckoutScreens";
import { dayText, monthText } from "../bits";

const nav = vi.hoisted(() => ({ url: "/payments", listeners: new Set<() => void>() }));
vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await import("react");
  const go = (u: string) => { nav.url = u; nav.listeners.forEach((l) => l()); };
  const router = { push: go, replace: go };
  const useUrl = () => useSyncExternalStore((l) => { nav.listeners.add(l); return () => nav.listeners.delete(l); }, () => nav.url, () => nav.url);
  return { useRouter: () => router, usePathname: () => useUrl().split("?")[0], useSearchParams: () => new URLSearchParams(useUrl().split("?")[1] ?? ""),
    useParams: () => ({ ref: useUrl().split("?")[0]!.split("/").pop() }) };
});
const at = (url: string) => { nav.url = url; };
const user = userEvent.setup();
const nb = (s: string) => s.replace(/ (?=[A-Z]{3}\b)/g, "\u00a0"); // in accessible names, amounts keep a no-break space
const show = () => render(<><PaymentsScreen /><Toaster /></>);
const press = async (name: string | RegExp) => user.click(await screen.findByRole("button", { name }));
const tab = async (name: string) => user.click(await screen.findByRole("tab", { name }));
const dialog = () => screen.findByRole("dialog");

beforeEach(() => { setMockMode(true); resetMock(); clearQueryCache(); setMockFeatures({ payments: "beta" }); at("/payments"); });
afterEach(() => { clearToasts(); resetFeatures(); setMockMode(null); vi.restoreAllMocks(); });

describe("what the server says about its payments", () => {
  it("shows the server's own words for practice mode, and none when it is live", async () => {
    const { unmount } = show();
    expect(await screen.findByText(/Practice payments: nothing is charged/)).toBeInTheDocument();
    unmount();
    setMockPayments({ mode: "live" });
    show();
    expect(await screen.findByRole("region", { name: "My wallet" })).toBeInTheDocument();
    expect(screen.queryByText(/practice|test payments|sandbox/i)).toBeNull();
  });
  it("closes paying while payments are paused, and keeps the balance and statement readable", async () => {
    setMockPayments({ paused: true });
    show();
    expect(await screen.findByText("Payments are paused.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Add money" })).toBeDisabled();
    expect(await screen.findByRole("list", { name: "Movements, newest first" })).toBeInTheDocument();
  });
});

describe("my wallet", () => {
  it("adds a fixed amount through the payment page and comes back to a booked top-up", async () => {
    const { unmount } = show();
    await press("Add money");
    await user.click(within(await dialog()).getByRole("button", { name: nb("50.00 CAD") }));
    await press(nb("Continue with 50.00 CAD"));
    await waitFor(() => expect(nav.url).toMatch(/^\/payments\/practice\/fake_cs_/));
    unmount();
    const practice = render(<PracticeScreen />);
    await press("Pretend to pay");
    await waitFor(() => expect(nav.url).toMatch(/^\/payments\/return\?status=success&checkout=/));
    practice.unmount();
    render(<ReturnScreen />);
    expect(await screen.findByText("The money is in the wallet.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open my wallet" })).toHaveAttribute("href", "/payments");
    expect((await payments.myWallet("CAD")).balance_minor).toBe(3000 + 5000);
  });

  it("checks a custom amount before leaving", async () => {
    const start = vi.spyOn(payments, "topUp");
    show();
    await press("Add money");
    const box = within(await dialog()).getByLabelText(/Or another amount/);
    await user.type(box, "0.20");
    expect(screen.getByText("The smallest top-up is 0.50 CAD.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    await user.clear(box);
    await user.type(box, "10000.01");
    expect(screen.getByText("The largest single top-up is 10,000.00 CAD.")).toBeInTheDocument();
    await user.clear(box);
    await user.type(box, "12.345");
    expect(screen.getByText("Write an amount such as 12.50.")).toBeInTheDocument();
    await user.clear(box);
    await user.type(box, "12.34");
    await press(nb("Continue with 12.34 CAD"));
    expect(start).toHaveBeenCalledWith("w_u_ada_cad", 1234, "card");
  });

  it("never follows a payment address that is not https", async () => {
    vi.spyOn(payments, "topUp").mockResolvedValue({ checkout_id: "c", url: "javascript:alert(1)", amount_minor: 2500, currency: "CAD", simulated: false });
    show();
    await press("Add money");
    await press(nb("Continue with 25.00 CAD"));
    expect(await screen.findByText(/no secure address/)).toBeInTheDocument();
    expect(nav.url).toBe("/payments");
  });

  it("lists movements with the running balance, filters them and clears the filters", async () => {
    show();
    const list = () => screen.findByRole("list", { name: "Movements, newest first" });
    const rows = within(await list()).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("\u221215.00 CAD");
    expect(rows[0]).toHaveTextContent("Balance 30.00 CAD");
    await user.click(screen.getByRole("radio", { name: "In" }));
    await waitFor(async () => expect(within(await list()).getAllByRole("listitem")).toHaveLength(1));
    expect(screen.getByText(/1 movement ·/)).toBeInTheDocument();
    await user.click(screen.getByLabelText("Type"));
    await user.click(screen.getByRole("option", { name: "Refund to the payer" }));
    expect(await screen.findByText("Nothing matches")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Clear filters" })[0]!);
    await waitFor(async () => expect(within(await list()).getAllByRole("listitem")).toHaveLength(3));
  });

  it("downloads the filtered statement as CSV", async () => {
    const saved: Blob[] = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: (b: Blob) => { saved.push(b); return "blob:x"; }, revokeObjectURL: () => undefined }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const csv = vi.spyOn(payments, "statementCsv");
    show();
    await user.click(await screen.findByRole("radio", { name: "Out" }));
    await press("Download these as CSV");
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(csv).toHaveBeenCalledWith("w_u_ada_cad", { direction: "out" });
    expect(await csv.mock.results[0]!.value).toMatch(/^date_utc,type,amount,currency,balance_after,note,transaction_id\r\n.*,charge,-5\.00,CAD,45\.00,/);
  });

  it("shows an unfinished top-up, checks it and stops it only after a question", async () => {
    show();
    await tab("Top-ups");
    const row = (await screen.findAllByRole("listitem")).find((x) => x.textContent!.includes("Waiting for payment"))!;
    await user.click(within(row).getByRole("button", { name: /Check the payment/ }));
    expect(await screen.findByText("The payment partner has not received it yet.")).toBeInTheDocument();
    await press("Stop this payment");
    await press("Yes, stop it");
    expect(await screen.findByText("Not completed")).toBeInTheDocument();
    expect(screen.queryByText("Waiting for payment")).toBeNull();
  });

  it("switches currency and opens a wallet in a new one", async () => {
    show();
    await user.click(await screen.findByLabelText("Currency"));
    await user.click(screen.getByRole("option", { name: /EUR/ }));
    expect(await screen.findByText("0.00 EUR")).toBeInTheDocument();
    expect(await screen.findByText("No movements yet")).toBeInTheDocument();
  });

  it("pays my own share from my wallet, and the balance follows", async () => {
    show();
    const owed = await screen.findByRole("region", { name: "Shares to pay" });
    await user.click(within(owed).getByRole("button", { name: /Pay my share of Shared workspace/ }));
    await press(nb("Pay 15.00 CAD from my wallet"));
    await waitFor(() => expect(within(screen.getByRole("region", { name: "My wallet" })).getByText("15.00 CAD")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /Pay my share of Shared workspace/ })).toBeNull();
  });
});

describe("a group's wallet", () => {
  it("opens from a notification, warns about a low balance and lets an admin set the limit", async () => {
    const n = { kind: "payments.wallet_low", source: "agora", data: { group_id: "g_bayes" } } as unknown as Notification;
    at(notificationLink(n)!);
    show();
    const w = await screen.findByRole("region", { name: "Wallet of Bayesian Methods Reading Group" });
    expect(within(w).getByText("Running low.")).toBeInTheDocument();
    await user.click(within(w).getByRole("button", { name: /Warning under/ }));
    const box = within(await dialog()).getByLabelText(/Warn under/);
    await user.clear(box);
    await user.type(box, "5");
    await press("Save");
    await waitFor(() => expect(screen.queryByText("Running low.")).toBeNull());
  });

  it("says who has paid, and lets a member cover, an admin waive or ask the pool", async () => {
    at("/payments?group=g_bayes");
    show();
    const now = await screen.findByRole("region", { name: monthText(new Date().toISOString().slice(0, 7)) });
    expect(within(now).getByText("1 of 3 settled")).toBeInTheDocument();
    expect(within(now).getByText(/Covered by Lin Haoran/)).toBeInTheDocument();
    expect(within(now).getByText(/Agora staff are deciding/)).toBeInTheDocument();
    await user.click(await within(now).findByRole("button", { name: nb("Pay 15.00 CAD for Lin Haoran") }));
    expect(within(await dialog()).getByText(/This is a gift/)).toBeInTheDocument();
    await press(nb("Pay 15.00 CAD from my wallet"));
    expect(await screen.findByText("2 of 3 settled")).toBeInTheDocument();
    await press("Waive");
    await press("Waive it");
    expect(await screen.findByText("Waived")).toBeInTheDocument();
  });

  it("shows refunds where the group looks for them", async () => {
    at("/payments?group=g_bayes");
    show();
    await tab("Top-ups");
    expect(await screen.findByText("20.00 CAD went back to the person who paid.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Write to support" })).toHaveAttribute("href", "/contact");
  });
});

describe("split plans", () => {
  const open = async () => { at("/payments?group=g_bayes"); show(); await tab("Split plans"); };

  it("needs custom parts to add up to 100% and previews what each person pays", async () => {
    const create = vi.spyOn(payments, "createPlan");
    await open();
    await press("New split plan");
    await user.type(screen.getByLabelText("What it is for"), "Reagents");
    await user.type(screen.getByLabelText(/Total each month/), "100");
    await user.click(screen.getByRole("radio", { name: "Custom" }));
    expect(screen.getByText("Total 0%: 100% still to share out")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Part of Ada Okafor, in percent"), "50");
    await user.type(screen.getByLabelText("Part of Lin Haoran, in percent"), "33.33");
    expect(screen.getByText("Total 83.33%: 16.67% still to share out")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start this plan" })).toBeDisabled();
    await user.type(screen.getByLabelText("Part of Sofía Ramírez, in percent"), "16.67");
    expect(await screen.findByText("33.33 CAD")).toBeInTheDocument();
    expect(screen.getByText(/Nobody is charged automatically/)).toBeInTheDocument();
    await press("Start this plan");
    expect(create).toHaveBeenCalledWith("g_bayes", { name: "Reagents", mode: "custom", monthly_amount_minor: 10000, currency: "CAD", payer_user_id: null, shares_bps: { u_ada: 5000, u_lin: 3333, u_sofia: 1667 } });
    expect(await screen.findByRole("article", { name: "Reagents" })).toBeInTheDocument();
  });

  it("leaves AI members out, and fills equal parts that total exactly 100%", async () => {
    await open();
    await press("New split plan");
    await user.click(screen.getByRole("radio", { name: "Custom" }));
    expect(screen.queryByLabelText(/Scribe/)).toBeNull();
    await press("Start from equal parts");
    expect(screen.getByText("Total 100%")).toBeInTheDocument();
    expect(screen.getByLabelText("Part of Ada Okafor, in percent")).toHaveValue("33.34");
  });

  it("asks who pays for a one-payer plan", async () => {
    const create = vi.spyOn(payments, "createPlan");
    await open();
    await press("New split plan");
    await user.type(screen.getByLabelText(/Total each month/), "20");
    await user.click(screen.getByRole("radio", { name: "One payer" }));
    expect(screen.getByRole("button", { name: "Start this plan" })).toBeDisabled();
    await user.click(screen.getByLabelText("Who pays"));
    await user.click(screen.getByRole("option", { name: "Lin Haoran" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Start this plan" })).toBeEnabled());
    await press("Start this plan");
    expect(create.mock.calls[0]![1]).toMatchObject({ mode: "single", payer_user_id: "u_lin", monthly_amount_minor: 2000 });
  });

  it("pauses, resumes, changes and ends a plan, each after saying what it means", async () => {
    await open();
    const card = () => screen.findByRole("article", { name: "Shared workspace" });
    await user.click(within(await card()).getByRole("button", { name: "Pause" }));
    expect(within(await card()).getByText(/Shares already open stay open/)).toBeInTheDocument();
    await user.click(within(await card()).getByRole("button", { name: "Pause it" }));
    expect(await within(await card()).findByText("Paused: no new shares are asked for.")).toBeInTheDocument();
    await user.click(within(await card()).getByRole("button", { name: "Resume Shared workspace" }));
    expect(await within(await card()).findByText(/Shares are next asked for on/)).toBeInTheDocument();
    await user.click(within(await card()).getByRole("button", { name: "Change Shared workspace" }));
    const amount = await screen.findByLabelText(/Total each month/);
    await user.clear(amount);
    await user.type(amount, "60");
    await waitFor(() => expect(screen.getByRole("button", { name: "Save the change" })).toBeEnabled());
    await press("Save the change");
    expect(await within(await card()).findByText(/60\.00 CAD a month/)).toBeInTheDocument();
    await user.click(within(await card()).getByRole("button", { name: "Cancel plan" }));
    await user.click(within(await card()).getByRole("button", { name: "Cancel it for good" }));
    expect(await within(await card()).findByText("Cancelled")).toBeInTheDocument();
    expect(within(await card()).queryByRole("button")).toBeNull();
  });

  it("tells a member when a part is not covered, without admin buttons", async () => {
    at("/payments?group=g_plankton");
    show();
    await tab("Split plans");
    expect(await screen.findByText("4.00 USD a month is not covered: someone with a part left the group. Nobody else pays more because of it.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Change|Pause|Cancel plan|New split plan/ })).toBeNull();
  });

  it("says that a vote is needed and that nothing changed yet", async () => {
    vi.spyOn(payments, "createPlan").mockResolvedValue({ status: "proposed", proposal_id: "p1" });
    const real = payments.groupWallets;
    vi.spyOn(payments, "groupWallets").mockImplementation(async (g) => ({ ...(await real(g)), changes_need_vote: true }));
    await open();
    await press("New split plan");
    await user.type(screen.getByLabelText(/Total each month/), "20");
    await waitFor(() => expect(screen.getByRole("button", { name: "Propose it to the group" })).toBeEnabled());
    await press("Propose it to the group");
    expect(await screen.findByText(/Nothing changes until the group agrees\./)).toBeInTheDocument();
  });
});

describe("the shared pool", () => {
  it("takes a gift and lists only my own", async () => {
    at("/payments?tab=pool");
    show();
    expect(await screen.findByText("250.00 USD")).toBeInTheDocument();
    expect(await screen.findByText("No top-ups yet")).toBeInTheDocument();
    await press("Give to the pool");
    await press(nb("Continue with 25.00 USD"));
    await waitFor(() => expect(nav.url).toMatch(/practice/));
  });
});

describe("coming back from the payment page", () => {
  it("says that nothing was charged after giving up", async () => {
    at("/payments/practice/fake_cs_co_open");
    const p = render(<PracticeScreen />);
    await press("Give up");
    await waitFor(() => expect(nav.url).toContain("/payments/return?status=cancel"));
    p.unmount();
    render(<ReturnScreen />);
    expect(await screen.findByText("This payment was never finished. Nothing was charged.")).toBeInTheDocument();
  });
  it("believes the server, not the address: status=success on an unpaid checkout still waits", async () => {
    at("/payments/return?status=success&checkout=co_open");
    render(<ReturnScreen />);
    expect(await screen.findByText("Waiting for payment")).toBeInTheDocument();
    expect(screen.queryByText("Paid")).toBeNull();
    await act(async () => { await payments.simulate("co_open", "paid"); });
    await press("Check now");
    expect(await screen.findByText("Paid")).toBeInTheDocument();
  });
  it("explains itself without a checkout and for one that is not mine", async () => {
    at("/payments/return");
    const { unmount } = render(<ReturnScreen />);
    expect(screen.getByText("Which payment?")).toBeInTheDocument();
    unmount();
    at("/payments/return?checkout=co_nope");
    render(<ReturnScreen />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("access", () => {
  it.each(["/payments", "/payments?group=g_bayes", "/payments?tab=pool"])("%s has no accessibility violations", async (url) => {
    at(url);
    const { container } = show();
    await screen.findByText(/Practice payments/);
    await waitFor(() => expect(container.querySelector("[aria-busy=true]")).toBeNull());
    const out = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(out.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`)).toEqual([]);
  });
  it("reads a calendar day as that day in every time zone", () => {
    expect(dayText(`${new Date().getFullYear()}-03-01`)).toBe("Mar 1");
    expect(monthText("2026-12")).toBe("December 2026");
  });
});
