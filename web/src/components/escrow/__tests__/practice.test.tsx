// The page that stands in for the payment partner on test servers, and where the deal sends people.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { escrow } from "@/lib/api/escrow";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { practicePath } from "../Funding";
import { sentence } from "../History";
import { PracticePayment } from "../PracticePayment";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace }), usePathname: () => "/escrow", useParams: () => ({ dealId: "deal_1" }), useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); replace.mockClear(); setMockMode(true); resetMock(); });
const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const page = { deal_id: "deal_1", title: "Soil cores", amount_minor: 12_000, currency: "USD", state: "accepted", your_role: "buyer" as const, payable: true, payout_ready: true };

describe("practice payment page", () => {
  it("lets the payment fail and be tried again, then goes back to the deal", async () => {
    vi.spyOn(escrow, "practice").mockResolvedValue(page);
    const pay = vi.spyOn(escrow, "practicePay").mockResolvedValueOnce(page).mockResolvedValueOnce({ ...page, state: "funded", payable: false });
    render(<PracticePayment />);
    expect(await screen.findByRole("note")).toHaveTextContent("no money moves");
    await press("Let the payment fail");
    expect(await screen.findByText(/The practice payment failed/)).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
    await press("Pretend to pay");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/escrow/deal_1"));
    expect(pay.mock.calls).toEqual([["deal_1", "failed"], ["deal_1", "paid"]]);
  });

  it("has nothing to press where the server has no practice page", async () => {
    vi.spyOn(escrow, "practice").mockRejectedValue(new ApiError(404, "Not Found"));
    render(<PracticePayment />);
    expect(await screen.findByText("There is no practice page here")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pretend to pay" })).toBeNull();
  });

  it("shows the seller their connected account and no way to pay", async () => {
    vi.spyOn(escrow, "practice").mockResolvedValue({ ...page, your_role: "seller", payable: false });
    render(<PracticePayment />);
    expect(await screen.findByText(/practice payout account is connected/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

it("opens only our own practice page in place", () => {
  expect(practicePath("http://localhost:3000/escrow/practice/d1")).toBe("/escrow/practice/d1");
  expect(practicePath("https://pay.example.org/c/1")).toBeNull();
  expect(practicePath("not a url at all://")).toBeNull();
});

it("sends a mediator to their cases, everyone else to the deal", () => {
  const n = (kind: string): Notification => ({ id: "n", kind, source: "agora", title: "", body: "", data: { deal_id: "d1" }, read: false, created_at: "" });
  expect(notificationLink(n("escrow_mediator"))).toBe("/escrow");
  expect(notificationLink(n("escrow_funded"))).toBe("/escrow/d1");
});

it("tells refunds that failed and bank reviews in plain words", () => {
  const at = (action: string) => sentence({ action, from: null, to: null, at: null } as never);
  expect(at("refund_failed")).toMatch(/did not take a refund/);
  expect(at("chargeback_closed")).toMatch(/finished its review/);
});
