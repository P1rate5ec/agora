import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { DealCard } from "../escrow/DealCard";
import { escrow } from "@/lib/api/escrow";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/vault", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); });

describe("Deal Card", () => {
  it("shows every term and lets the buyer sign", async () => {
    const deal = await escrow.get("deal_1");
    const onChange = vi.fn();
    render(<DealCard deal={deal} onChange={onChange} />);
    const card = screen.getByRole("article", { name: "Deal Card" });
    for (const k of ["Parties", "Deliverable", "Check", "Price", "Licence", "Arbiter"]) expect(within(card).getByText(k)).toBeInTheDocument();
    expect(within(card).getByText(/not legal/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Sign the Deal Card" }));
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ state: "accepted" })));
  });
});
