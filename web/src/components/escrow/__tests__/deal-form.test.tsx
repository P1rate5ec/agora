// Writing a new deal, the list of deals, and the sums and words behind the screens.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { escrow, type Deal } from "@/lib/api/escrow";
import { qrMatrix } from "@/lib/qr";
import { chooseOption } from "@/test/select";
import EscrowPage from "@/app/(app)/escrow/page";
import { sentence } from "../History";
import { bpsOf, changeWords, feeOf, minorText, money, splitOf, toMinor } from "../words";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/escrow", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); setMockMode(true); resetMock(); });
const user = userEvent.setup();

async function pick(label: string, name: string) {
  await user.type(screen.getByRole("combobox", { name: label }), name.slice(0, 4));
  await user.click(await screen.findByRole("option", { name: new RegExp(name) }));
}

describe("new deal", () => {
  it("creates a card deal with a person picked by name and steps that add up", async () => {
    const create = vi.spyOn(escrow, "create");
    render(<EscrowPage />);
    await user.click(await screen.findByRole("button", { name: "New deal" }));
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose who does the work.");
    expect(create).not.toHaveBeenCalled();
    await pick("Who does the work", "Sofía Ramírez");
    await user.type(screen.getByLabelText("Title"), "Re-run");
    await user.type(screen.getByLabelText("What is delivered"), "A notebook");
    await user.click(screen.getByLabelText("Currency"));
    expect(screen.getAllByRole("option").map((o) => o.dataset.value)).toEqual(["USD", "EUR", "GBP", "CAD"]);
    await user.keyboard("{Escape}");
    await user.type(screen.getByLabelText("Price in USD"), "100");
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    await user.type(screen.getAllByLabelText("Price in USD")[1]!, "150.50");
    await user.type(screen.getByLabelText(/Agreed total/), "300");
    expect(screen.getByText(/49\.50\s[A-Z]{3} is missing/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Make the last step fit" }));
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    const body = create.mock.calls[0]![0];
    expect(body).toMatchObject({ seller_id: "u_sofia", rail: "card", currency: "USD" });
    expect(body.milestones.map((m) => m.amount_minor)).toEqual([10000, 20000]);
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/escrow\/deal_/)));
  }, 20_000);

  it("creates a Bitcoin deal in satoshis, as the seller", async () => {
    const create = vi.spyOn(escrow, "create");
    render(<EscrowPage />);
    await user.click(await screen.findByRole("button", { name: "New deal" }));
    await user.click(screen.getByRole("radio", { name: "I do the work" }));
    await pick("Who pays", "Sofía Ramírez");
    await chooseOption(screen.getByLabelText("Payment"), "crypto", user);
    await user.type(screen.getByLabelText("Title"), "Simulation");
    await user.type(screen.getByLabelText("What is delivered"), "Code");
    await user.type(screen.getByLabelText("Price in BTC"), "0.00100001");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(create.mock.calls[0]![0]).toMatchObject({ seller_id: "u_ada", buyer_id: "u_sofia", rail: "crypto", currency: "BTC", milestones: [{ amount_minor: 100_001 }] });
  }, 20_000);
});

describe("deals", () => {
  it("puts what waits for you first and keeps finished deals apart", async () => {
    render(<EscrowPage />);
    const mine = await screen.findByRole("region", { name: "Waiting for you" });
    expect(within(mine).getByRole("link", { name: /Re-analyse the soil core dataset/ })).toHaveAttribute("href", "/escrow/deal_1");
    expect(within(mine).getByRole("link", { name: /Digitise old herbarium labels/ })).toHaveTextContent("You are the arbiter");
    expect(screen.queryByText("Proofread a methods section")).toBeNull();
    await user.click(screen.getByRole("radio", { name: "Finished (1)" }));
    expect(screen.getByRole("link", { name: /Proofread/ })).toBeInTheDocument();
  });
  it("explains itself when there is no deal", async () => {
    vi.spyOn(escrow, "list").mockResolvedValue([]);
    render(<EscrowPage />);
    await user.click(await screen.findByRole("button", { name: "Write a deal" }));
    expect(screen.getByRole("form", { name: "New deal" })).toBeInTheDocument();
  });
});

describe("sums and words", () => {
  it("reads amounts exactly", () => {
    expect(["1,200.50", "0.1", "12", "1200,5"].map((x) => toMinor(x, "USD"))).toEqual([120050, 10, 1200, 120050]);
    expect(["", "0", "-1", "1.234", "1e3", "abc"].map((x) => toMinor(x, "USD"))).toEqual([null, null, null, null, null, null]);
    expect(toMinor("0.00000001", "BTC")).toBe(1);
    expect(toMinor("0.000000001", "BTC")).toBeNull();
    expect([minorText(120050, "USD"), minorText(100001, "BTC"), money(1, "BTC")]).toEqual(["1200.50", "0.00100001", "0.00000001\u00a0BTC"]);
  });
  it("divides like the server: the buyer's part of each step rounded down, no cent lost", () => {
    const deal = { rail: "card", fee_bps: 300, milestones: [{ state: "pending", amount_minor: 101 }, { state: "delivered", amount_minor: 33 }, { state: "released", amount_minor: 999 }] } as unknown as Deal;
    for (const bps of [0, 1, 3333, 5000, 9999, 10000]) {
      const s = splitOf(deal, bps);
      expect(s.buyer + s.seller + s.fee).toBe(134);
    }
    expect(splitOf(deal, 5000).buyer).toBe(66);
    expect([feeOf(50, 300), feeOf(17, 300), feeOf(16, 300)]).toEqual([2, 1, 0]);
    expect([bpsOf("33.33"), bpsOf("101"), bpsOf("")]).toEqual([3333, null, null]);
  });
  it("words the history and changed terms without codes", () => {
    expect(sentence({ action: "signed", by: "buyer", from: null, to: null })).toBe("The buyer signed the terms");
    expect(sentence({ action: "signed", by: "buyer", yours: true, from: null, to: null })).toBe("You signed the terms");
    expect(sentence({ action: "funded", by: "system", from: null, to: null })).toBe("The deal was paid");
    expect([changeWords("milestones.1.amount_minor"), changeWords("card.licence")]).toEqual(["Step 2: price", "Licence and ownership"]);
  });
  it("draws a QR code with the three corner marks and refuses what does not fit", () => {
    const m = qrMatrix("bitcoin:bcrt1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qzf4jry?amount=0.0025");
    const n = m.length;
    expect((n - 17) % 4).toBe(0);
    for (const [r, c] of [[0, 0], [0, n - 7], [n - 7, 0]] as const) expect(m[r]!.slice(c, c + 7).every(Boolean) && m[r + 6]!.slice(c, c + 7).every(Boolean) && m[r + 3]![c + 3]).toBe(true);
    expect(() => qrMatrix("x".repeat(3000))).toThrow();
  });
});
