// Staff: refunds that did not arrive (escrow and payments), and a survey whose payment is contested.
import { beforeEach, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFeatures } from "@/lib/api/mock/features";
import { staffEscrow } from "@/lib/api/staffEscrow";
import { staffQueues } from "@/lib/api/staffQueues";
import { EscrowStaff } from "../EscrowStaff";
import { PaymentQueues } from "../queues/PaymentQueues";
import { SurveyQueue } from "../queues/CommunityQueues";

beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); setMockFeatures({ escrow: "ga", payments: "ga", surveys: "ga" }); });
const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));
async function decide(open: string | RegExp, yes: string) {
  await press(open);
  const box = await screen.findByRole("dialog");
  await userEvent.type(within(box).getByRole("textbox"), "asked the partner");
  await userEvent.click(within(box).getByRole("button", { name: yes }));
}

it("escrow: records a refund that was returned by hand", async () => {
  const settle = vi.spyOn(staffEscrow, "settleRefund");
  render(<EscrowStaff />);
  await decide("Returned by hand: refund of deal deal_r1", "Record it");
  await waitFor(() => expect(settle).toHaveBeenCalledWith("ref_1", "by_hand", "asked the partner"));
  expect(await screen.findByText("Every refund arrived.")).toBeInTheDocument();
});

it("payments: offers only what the server allows for a refund that failed", async () => {
  const resolve = vi.spyOn(staffQueues, "resolveWebhook");
  render(<PaymentQueues />);
  await userEvent.click(await screen.findByRole("radio", { name: "Held" }).catch(() => screen.findByRole("button", { name: "Held" })));
  await screen.findByRole("button", { name: "Returned by hand: refund wh_3" });
  expect(screen.queryByRole("button", { name: /Leave in the wallet/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "Dismiss: message wh_3" })).toBeNull();
  await decide("Send again: refund wh_3", "Send again");
  await waitFor(() => expect(resolve).toHaveBeenCalledWith("wh_3", "retry", "asked the partner"));
});

it("surveys: a contested payment is marked, and cannot be reopened by hand", async () => {
  vi.spyOn(staffQueues, "reportedSurveys").mockResolvedValue([{ id: "s1", title: "Lab habits", description: "", status: "paused", reports: 0, questions: [{}], sponsored: false, payment_hold: "open" }]);
  render(<SurveyQueue />);
  expect(await screen.findByText("payment contested")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Reopen Lab habits" })).toBeNull();
});
