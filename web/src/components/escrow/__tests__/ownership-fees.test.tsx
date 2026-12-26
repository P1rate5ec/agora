// Ownership only changes hands when it is written into the terms, and the seller sees Agora's fee and its state.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { escrow, type Deal } from "@/lib/api/escrow";
import EscrowPage from "@/app/(app)/escrow/page";
import { DealCard } from "../DealCard";
import { feeHow } from "../Fees";
import { fromDeal, problemsOf, toApi } from "../termsDraft";
import { valueWords } from "../words";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/escrow", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });
const user = userEvent.setup();
const show = async (id: string, change: Partial<Deal> = {}) => render(<DealCard deal={{ ...(await escrow.get(id)), ...change }} onChange={vi.fn()} onGone={vi.fn()} />);

describe("ownership of registered work", () => {
  it("is off by default and the seller adds it from their own titles", async () => {
    const save = vi.spyOn(escrow, "changeTerms");
    await show("deal_changed"); // u_ada is the seller
    await user.click(screen.getByRole("button", { name: "Suggest a change" }));
    const box = await screen.findByRole("checkbox", { name: /ownership share passes to the buyer/ });
    expect(box).not.toBeChecked();
    await user.click(box);
    await user.click(screen.getByRole("button", { name: "Save the terms" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/choose the work that changes hands/);
    expect(save).not.toHaveBeenCalled();
    await user.click(await screen.findByRole("checkbox", { name: /Alpine soil cores \(you own 75%\)/ }));
    await user.type(screen.getByLabelText(/Share of the whole work/), "50");
    await user.click(screen.getByRole("button", { name: "Save the terms" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0]![1].card!.licence).toMatchObject({ ipregistry_record_ids: ["ti_cores"], transfer_share_bps: 5000 });
  });

  it("is said in the terms and again before signing", async () => {
    const d = await escrow.get("deal_1");
    await show("deal_1", { card: { ...d.card, licence: { terms: "CC0", ipregistry_record_ids: ["ti_cores"], transfer_share_bps: 2500 } } });
    expect(await screen.findByRole("link", { name: "Alpine soil cores" })).toHaveAttribute("href", "/ip-registry/titles/ti_cores");
    expect(screen.getByText("Ownership").parentElement).toHaveTextContent("25% of Alpine soil cores passes from the seller to the buyer after the last payment.");
    await user.click(screen.getByRole("button", { name: "Sign the terms" }));
    expect(screen.getByRole("dialog")).toHaveTextContent(/Ownership: 25% of the registered work named in the terms passes to you/);
  });

  it("a deal that only names a work says that nothing changes hands", async () => {
    const d = await escrow.get("deal_1");
    await show("deal_1", { card: { ...d.card, licence: { terms: "CC0", ipregistry_record_ids: ["ti_cores"] } } });
    expect(screen.getByText("Ownership").parentElement).toHaveTextContent(/Stays as it is/);
  });

  it("the buyer can take it out but not name someone else's work", async () => {
    await show("deal_1");
    await user.click(screen.getByRole("button", { name: "Suggest a change" }));
    expect(await screen.findByRole("checkbox", { name: /ownership share passes/ })).toBeDisabled();
    const d = await escrow.get("deal_1");
    const withIt = { ...d, card: { ...d.card, licence: { terms: "", ipregistry_record_ids: ["ti_cores"], transfer_share_bps: 2500 } } } as Deal;
    const t = fromDeal(withIt);
    expect([t.transfer, t.share, problemsOf(t)]).toEqual([true, "25", []]);
    expect(toApi({ ...t, transfer: false }, withIt).card!.licence!.transfer_share_bps).toBeUndefined();
    expect(valueWords("card.licence", withIt.card!.licence, "USD")).toBe("25% of the ownership of the named work passes to the buyer");
  });
});

describe("Agora's fee", () => {
  it("lists the seller's fees across deals, and says nothing to people who sold nothing", async () => {
    vi.spyOn(escrow, "fees").mockResolvedValue({ totals: [{ currency: "USD", status: "due", amount_minor: 1200, count: 1 }, { currency: "USD", status: "paid", amount_minor: 900, count: 1 }],
      lines: [{ id: "f1", deal_id: "deal_work", milestone_id: "m", amount_minor: 1200, currency: "USD", status: "due", mode: "invoice", invoice_ref: null, at: "2026-12-01T10:00:00Z", changed_at: null, deal_title: "Buoy data" }] });
    render(<EscrowPage />);
    await user.click(await screen.findByText("Fees to Agora"));
    const list = screen.getByRole("list", { name: "Fees to Agora" });
    expect(within(list).getByText("Not billed yet")).toBeInTheDocument();
    expect(screen.getByText(/12\.00\s[A-Z]{3} open/)).toBeInTheDocument();
  });

  it("words the three ways it is collected", () => {
    const d = { rail: "card", buyer_group_id: null } as Deal;
    expect(feeHow({ ...d, fee_mode: "invoice" })).toMatch(/Billed to the seller separately/);
    expect(feeHow({ ...d, fee_mode: "application" })).toMatch(/Taken out of the card payment/);
    expect(feeHow({ ...d, buyer_group_id: "g" })).toMatch(/Taken from the seller's part/);
  });
});
