// Admins record what happened to a fee; nothing is charged from the page.
import { beforeEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFeatures } from "@/lib/api/mock/features";
import { staffEscrow } from "@/lib/api/staffEscrow";
import { chooseOption } from "@/test/select";
import { EscrowFees } from "../EscrowFees";

beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });

it("asks for the invoice number, then moves the fee to billed", async () => {
  setMockFeatures({ escrow: "ga" });
  const user = userEvent.setup(), set = vi.spyOn(staffEscrow, "setFee");
  render(<EscrowFees />);
  await user.click(await screen.findByRole("button", { name: /^Billed: .*12\.00/ }));
  await user.click(screen.getByRole("button", { name: "Billed" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/number of the invoice/);
  await user.type(screen.getByLabelText(/Number of the invoice/), "2027-015");
  await user.click(screen.getByRole("button", { name: "Billed" }));
  await vi.waitFor(() => expect(set).toHaveBeenCalledWith("fee_1", "invoiced", "2027-015", ""));
  expect(await screen.findByText("No fee in this state.")).toBeInTheDocument();
  await chooseOption(screen.getByLabelText("Show fees"), "invoiced", user);
  expect(await screen.findByText(/invoice 2027-015/)).toBeInTheDocument();
});
