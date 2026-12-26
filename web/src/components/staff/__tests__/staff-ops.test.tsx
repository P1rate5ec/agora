// Operations, escrow decisions and feature queues: who sees what, the confirm sheet, reasons, and refusals in words.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { resetFeatures, setMockFeatures } from "@/lib/api/mock/features";
import { clearQueryCache } from "@/lib/queryCache";
import { chooseOption } from "@/test/select";
import { devSession, resetSessionStoreForTests, setSession } from "@/lib/auth/session";
import { staffOps } from "@/lib/api/staffOps";
import { staffEscrow, type EscrowDisputeRow } from "@/lib/api/staffEscrow";
import { staffQueues } from "@/lib/api/staffQueues";
import { visibleStaffNav } from "@/lib/nav";
import { MediatorCases } from "@/components/escrow/MediatorCases";
import { escrow } from "@/lib/api/escrow";
import { Operations } from "../Operations";
import { bpsOf, EscrowStaff } from "../EscrowStaff";
import { FeatureQueues } from "../FeatureQueues";
import { MemberRepairs } from "../MemberRepairs";
import { ReportedText } from "../ReportedText";

const as = (roles: string) => { resetSessionStoreForTests(); setSession(devSession(`u_ada${roles ? `:${roles}` : ""}`)); };
beforeEach(() => { setMockMode(true); resetMock(); clearQueryCache(); as("admin"); });
afterEach(() => { resetFeatures(); setMockMode(null); vi.restoreAllMocks(); });
const user = userEvent.setup();
const press = async (name: string | RegExp) => user.click(await screen.findByRole("button", { name }));
const sheet = () => screen.getByRole("dialog");

describe("Operations", () => {
  it("is closed to members and leaves admin tabs out for moderators", async () => {
    as("");
    const { unmount } = render(<Operations />);
    expect(await screen.findByText("Staff only")).toBeInTheDocument();
    unmount();
    clearQueryCache();
    as("moderator");
    render(<Operations />);
    expect((await screen.findAllByRole("tab")).map((t) => t.textContent)).toEqual(["Health", "Accounts", "Page errors", "Staff access", "Launch"]);
    expect(await screen.findByRole("listitem", { name: "Member u_new1" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retry/ })).toBeNull();
  });

  it("retries one account set-up only after the confirm sheet", async () => {
    const retry = vi.spyOn(staffOps, "retryProvisioning");
    render(<Operations />);
    await press("Retry member u_new1");
    expect(sheet()).toHaveTextContent("Accounts that already exist are kept");
    expect(retry).not.toHaveBeenCalled();
    await user.click(within(sheet()).getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledWith("u_new1");
    await waitFor(() => expect(screen.queryByRole("listitem", { name: "Member u_new1" })).toBeNull());
  });

  it("retries a deletion and offers no way to stop one", async () => {
    render(<Operations />);
    await press("Retry steps of the deletion of member u_gone1");
    expect(sheet()).toHaveTextContent("deletes the rest of the member's data for good");
    await user.click(within(sheet()).getByRole("button", { name: "Retry steps" }));
    expect(await screen.findByText("No deletion is unfinished.")).toBeInTheDocument();
  });

  it("shows whether e-mail to members leaves Agora", async () => {
    const health = vi.spyOn(staffOps, "mailHealth");
    const base = { relay: "smtp" as const, ok: false, retrying: 0, oldest_retrying_at: null, failed_7d: 0, last_error: "", last_error_at: null };
    const show = async () => { const r = render(<Operations />); await user.click(await screen.findByRole("tab", { name: /Deliver/ })); return r; };
    let r = await show();
    expect(await screen.findByText(/E-mail is leaving Agora/)).toBeInTheDocument();
    r.unmount();
    health.mockResolvedValue({ ...base, relay: "none", retrying: 4 });
    r = await show();
    expect(await screen.findByText(/No mail server is set/)).toHaveTextContent("(4 waiting)");
    r.unmount();
    health.mockResolvedValue({ ...base, retrying: 2, failed_7d: 1, last_error: "NotSent:timeout" });
    await show();
    const list = await screen.findByRole("list", { name: "E-mail problems" });
    expect(list).toHaveTextContent("2 waiting for another try");
    expect(list).toHaveTextContent("1 given up in the last 7 days");
    expect(list).toHaveTextContent("NotSent:timeout");
  });

  it("pauses a part of Agora only with a reason, and says what stops", async () => {
    const put = vi.spyOn(staffOps, "setSwitch");
    render(<Operations />);
    await user.click(await screen.findByRole("tab", { name: "Safety" }));
    await press("Pause Exports");
    expect(sheet()).toHaveTextContent("Nobody can download data");
    await user.click(within(sheet()).getByRole("button", { name: "Pause for everyone" }));
    expect(within(sheet()).getByRole("alert")).toHaveTextContent("at least 10 characters");
    expect(put).not.toHaveBeenCalled();
    await user.type(within(sheet()).getByLabelText(/Reason/), "Unusual downloads tonight");
    await user.click(within(sheet()).getByRole("button", { name: "Pause for everyone" }));
    expect(put).toHaveBeenCalledWith("exports", true, "Unusual downloads tonight");
    expect(await screen.findByRole("button", { name: "Resume Exports" })).toBeInTheDocument();
  });

  it("offers no retry for deliveries that could pay twice", async () => {
    render(<Operations />);
    await user.click(await screen.findByRole("tab", { name: "Delivery" }));
    await press("Show items of payments.payout");
    expect(await screen.findByRole("listitem", { name: "Item ob_3" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry item ob_3" })).toBeNull();
    await press("Show items of notify.push");
    expect(await screen.findByRole("button", { name: "Retry item ob_1" })).toBeInTheDocument();
  });

  it("asks for the two-step sign-in when the server withheld the role, and says so when the role is missing", async () => {
    vi.spyOn(staffOps, "provisioning").mockRejectedValue(new ApiError(403, "moderators only"));
    vi.spyOn(staffOps, "erasures").mockRejectedValue(new ApiError(503, "down"));
    render(<Operations />);
    const box = await screen.findByRole("region", { name: "Accounts not set up" });
    await waitFor(() => expect(box).toHaveTextContent(/two-step|sign in again/i));
    expect(within(await screen.findByRole("region", { name: "Account deletions" })).getByText(/Could not load/)).toBeInTheDocument();
  });
});

describe("Escrow decisions", () => {
  beforeEach(() => setMockFeatures({ escrow: "ga" }));

  it("reads a buyer's share as basis points and nothing else", () => {
    expect([bpsOf("25"), bpsOf("33,33"), bpsOf("100"), bpsOf("0")]).toEqual([2500, 3333, 10000, 0]);
    expect([bpsOf("101"), bpsOf("-1"), bpsOf("1e1"), bpsOf(""), bpsOf("12.345")]).toEqual([null, null, null, null, null]);
  });

  it("names both amounts before it divides the money, and sends the split with the reason", async () => {
    const go = vi.spyOn(staffEscrow, "resolve");
    render(<EscrowStaff />);
    await press("Divide the money of deal deal_d1");
    await user.type(within(sheet()).getByLabelText(/goes back to the buyer/), "25");
    expect(sheet()).toHaveTextContent(/200\.00.*back to the buyer.*600\.00.*to the seller/);
    await user.click(within(sheet()).getByRole("button", { name: "Decide and pay out" }));
    expect(go).not.toHaveBeenCalled();
    await user.type(within(sheet()).getByLabelText(/Reason/), "Half of the work was delivered");
    await user.click(within(sheet()).getByRole("button", { name: "Decide and pay out" }));
    expect(go).toHaveBeenCalledWith("dis_1", { buyer_bps: 2500, seller_bps: 7500, reason: "Half of the work was delivered" });
  });

  it("gives staff who are part of a deal no buttons", async () => {
    render(<EscrowStaff />);
    const own = await screen.findByRole("listitem", { name: "Dispute dis_2" });
    expect(own).toHaveTextContent("you are part of this deal");
    expect(within(own).queryAllByRole("button")).toHaveLength(0);
  });

  it("says what arrived and what the deal says before a held payment is accepted", async () => {
    render(<EscrowStaff />);
    await press("Accept the payment for deal deal_h1");
    expect(sheet()).toHaveTextContent(/500\.00.*although the partner reported.*450\.00/);
    await user.keyboard("{Escape}");
    expect(await screen.findByRole("listitem", { name: "Deal deal_h1" })).toBeInTheDocument();
  });

  it("shows a named mediator their case, and nothing to everyone else", async () => {
    const { container, unmount } = render(<MediatorCases />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
    unmount();
    const row = { ...((await staffEscrow.queue()).disputes[0] as EscrowDisputeRow), title: "Soil cores", statement: "Late.", opened_by: "u_lin", milestones: [] };
    vi.spyOn(escrow, "mediatorCases").mockResolvedValue([row]);
    render(<MediatorCases />);
    expect(await screen.findByRole("heading", { name: "Disputes for you to decide" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Divide the money of deal deal_d1" })).toBeInTheDocument();
  });
});

describe("Feature queues", () => {
  it("asks for nothing and shows no tab while the features are off", async () => {
    const orgs = vi.spyOn(staffQueues, "orgs");
    render(<FeatureQueues />);
    // The AI module is off in the launch set as well, so nothing is left.
    expect(await screen.findByText("No feature queue")).toBeInTheDocument();
    expect(orgs).not.toHaveBeenCalled();
  });

  it("shows only the queues of enabled features, and admin queues only to admins", async () => {
    setMockFeatures({ business: "ga", payments: "ga", surveys: "labs", raceradar: "ga" });
    const { unmount } = render(<FeatureQueues />);
    await screen.findByRole("tab", { name: "Business" });
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Business", "Surveys", "Payments", "Jobs"]);
    unmount();
    clearQueryCache();
    as("moderator");
    render(<FeatureQueues />);
    await screen.findByRole("tab", { name: "Business" });
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Business", "Surveys"]);
    expect(screen.queryByRole("region", { name: "Plan changes" })).toBeNull();
  });

  it("turns a plan request down with a reason, or sets the plan for the cycle that was paid", async () => {
    setMockFeatures({ business: "ga" });
    const reject = vi.spyOn(staffQueues, "rejectPlan");
    const set = vi.spyOn(staffQueues, "setPlan");
    render(<FeatureQueues />);
    await press("Set plan of Mycelia Labs");
    expect(sheet()).toHaveTextContent("run for a month");
    await user.type(within(sheet()).getByLabelText(/How it was paid/), "Invoice 12 settled");
    set.mockRejectedValueOnce(new Error("no"));
    await user.click(within(sheet()).getByRole("button", { name: "Set plan" }));
    expect(set).toHaveBeenCalledWith("mycelia-labs", "startup_plus", "monthly", "Invoice 12 settled");
    await user.click(within(sheet()).getByRole("button", { name: "Cancel" }));
    await press("Keep current plan of Mycelia Labs");
    await user.type(within(sheet()).getByLabelText(/sent to them/), "The invoice was not paid");
    await user.click(within(sheet()).getByRole("button", { name: "Keep current plan" }));
    expect(reject).toHaveBeenCalledWith("pr_1", "The invoice was not paid");
    expect(await screen.findByText("No organisation is waiting for a plan.")).toBeInTheDocument();
  });

  it("removes a reported canon entry and takes a published record down, each with a reason", async () => {
    setMockFeatures({ tickles: "ga", settleit: "ga" });
    render(<FeatureQueues />);
    await press(/^Remove: The old mayor/);
    expect(sheet()).toHaveTextContent("words, with every earlier version, are erased");
    await user.type(within(sheet()).getByLabelText(/Reason/), "Accuses a real person");
    await user.click(within(sheet()).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(screen.queryByText(/The old mayor/)).toBeNull());
    await user.click(screen.getByRole("tab", { name: "Settle It" }));
    await press(/^Take down Does the new buffer/);
    await user.type(within(sheet()).getByLabelText(/Reason/), "Names a colleague");
    await user.click(within(sheet()).getByRole("button", { name: "Take down" }));
    expect(await screen.findByText("No published record was reported.")).toBeInTheDocument();
  });

  it("says that the verified mark only shows on plans that include it", async () => {
    setMockFeatures({ business: "ga" });
    const row = { kind: "startup", tagline: "", website: "", verified: false, status: "active", created_by: "u_lin", created_at: null };
    vi.spyOn(staffQueues, "orgs").mockResolvedValue([{ ...row, slug: "a", name: "Alder", plan: "startup_plus" }, { ...row, slug: "b", name: "Birch", plan: "business" }]);
    render(<FeatureQueues />);
    await press("Verify Alder");
    expect(within(sheet()).getByText(/only on the Business and Partner plans; this one is on Startup\./)).toBeInTheDocument();
    await user.click(within(sheet()).getByRole("button", { name: "Cancel" }));
    await press("Verify Birch");
    expect(within(sheet()).getByText(/^Members see a verified mark/)).toBeInTheDocument();
  });

  it("shows the limit over everything first, and says a change is for everyone", async () => {
    setMockFeatures({ agents: "ga" });
    const put = vi.spyOn(staffQueues, "setBudget");
    render(<FeatureQueues />);
    expect(await screen.findByLabelText("Whose limits")).toHaveTextContent("Everything together");
    expect(screen.queryByLabelText("Member name")).toBeNull();
    await press("Show limits");
    await press("Change limits");
    expect(sheet()).toHaveTextContent("This is the most Agora can spend on AI, for every member and group together.");
    await user.click(within(sheet()).getByRole("button", { name: "Save limits" }));
    expect(put).toHaveBeenCalledWith("global", "all", { daily_tokens: 200000, monthly_tokens: 3000000, daily_usd: 2, monthly_usd: 30 });
  });

  it("changes the AI limit of one member found by name", async () => {
    setMockFeatures({ agents: "ga" });
    const put = vi.spyOn(staffQueues, "setBudget");
    render(<FeatureQueues />);
    await screen.findByLabelText("Whose limits");
    await chooseOption(screen.getByLabelText("Whose limits"), "owner", user);
    await user.type(await screen.findByLabelText("Member name"), "Lin");
    await press("Choose Lin Haoran");
    await press("Show limits");
    await press("Change limits");
    const f = within(sheet()).getByLabelText("US$ a day");
    await user.clear(f);
    await user.type(f, "-3");
    await user.click(within(sheet()).getByRole("button", { name: "Save limits" }));
    expect(within(sheet()).getByRole("alert")).toHaveTextContent("enter a number from 0");
    await user.clear(f);
    await user.type(f, "1.5");
    await user.click(within(sheet()).getByRole("button", { name: "Save limits" }));
    expect(put).toHaveBeenCalledWith("owner", "u_lin", { daily_tokens: 200000, monthly_tokens: 3000000, daily_usd: 1.5, monthly_usd: 30 });
  });
});

describe("Member repairs and reported text", () => {
  it("resets an age check with a reason, never the staff member's own", async () => {
    const reset = vi.spyOn(staffOps, "resetAgeCheck");
    const { unmount } = render(<MemberRepairs userId="u_lin" />);
    await press("Reset age check");
    await user.type(within(sheet()).getByLabelText(/Reason/), "Typed the wrong year");
    await user.click(within(sheet()).getByRole("button", { name: "Reset it" }));
    expect(reset).toHaveBeenCalledWith("u_lin", "Typed the wrong year");
    unmount();
    render(<MemberRepairs userId="u_ada" />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Reset age check" })).toBeDisabled());
  });

  it("sends an account's state again for admins only", async () => {
    const { unmount } = render(<MemberRepairs userId="u_lin" />);
    await press("Send state again");
    await user.click(within(sheet()).getByRole("button", { name: "Send again" }));
    await waitFor(() => expect(screen.getByRole("list", { name: "Chat and feed account" })).toHaveTextContent("Feed: in line with Agora"));
    unmount();
    clearQueryCache();
    as("moderator");
    render(<MemberRepairs userId="u_lin" />);
    await screen.findByRole("list", { name: "Chat and feed account" });
    expect(screen.queryByRole("button", { name: "Send state again" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Give the nod" })).toBeNull();
  });

  it("opens the reported text only on request, because each reading is logged", async () => {
    const read = vi.spyOn(staffOps, "forumText");
    render(<ReportedText reportKind="question_post" targetId="p1" />);
    expect(read).not.toHaveBeenCalled();
    await press("Read the reported text");
    expect(read).toHaveBeenCalledWith("post", "p1");
    await press("Take off");
    await user.type(within(sheet()).getByLabelText(/Reason/), "Calls for violence");
    await user.click(within(sheet()).getByRole("button", { name: "Take off" }));
    expect(await screen.findByRole("button", { name: "Put back" })).toBeInTheDocument();
  });

  it("offers nothing for reports of other kinds", () => {
    const { container } = render(<ReportedText reportKind="feed_status" targetId="s1" />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("staff navigation", () => {
  const nav = (modules: Record<string, "ga" | "core">) => visibleStaffNav({ modules, staff: true }).map((n) => n.href);
  it("lists escrow and feature queues only when a feature needs them", () => {
    expect(nav({})).toEqual(["/staff-today", "/moderation", "/support-queue", "/operations", "/waitlist-staff"]);
    expect(nav({ escrow: "ga" })).toContain("/escrow-staff");
    expect(nav({ surveys: "ga" })).toContain("/feature-queues");
  });
});
