// Look Then Pay, walked in the mock: find and buy, list and hand over, stop, edit.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockPartnerMoves, SAMPLE_SHA, sampleCsv } from "@/lib/api/mock/lookthenpay";
import { lookThenPay } from "@/lib/api/lookthenpay";
import { notificationLink } from "@/lib/api/notifications";
import * as browserCrypto from "@/lib/browserCrypto";
import { clearSession, devSession, setSession } from "@/lib/auth/session";
import { axeViolations } from "@/test/axe";
import { ListingForm } from "../ListingForm";
import { ListingView } from "../ListingView";
import { Market } from "../Market";
import { openPackage, safeName, WrongFile } from "../openPackage";
import { PurchaseView } from "../PurchaseView";

const nav = { push: vi.fn(), replace: vi.fn(), back: vi.fn(), tab: "" };
vi.mock("next/navigation", () => ({
  useRouter: () => nav, usePathname: () => "/look-then-pay", useSearchParams: () => new URLSearchParams(nav.tab ? { tab: nav.tab } : {}), useParams: () => ({}),
}));
const csv = () => new File([sampleCsv()], "samples.csv", { type: "text/csv" });

beforeEach(() => { setMockMode(true); resetMock(); setSession(devSession("u_ada")); nav.tab = ""; nav.push.mockReset(); nav.replace.mockReset(); });
afterEach(() => { setMockMode(null); clearSession(); vi.restoreAllMocks(); });

describe("buying", () => {
  it("finds a listing by words and shows price, claims and who sells it", async () => {
    const user = userEvent.setup();
    render(<Market />);
    expect(await screen.findByRole("link", { name: /Copepod counts/ })).toHaveAttribute("href", "/look-then-pay/ltpl_1");
    expect(screen.getByText("240.00 EUR")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Search listings"), "surge");
    await waitFor(() => expect(screen.queryByRole("link", { name: /Copepod counts/ })).toBeNull());
    expect(await screen.findByRole("link", { name: /storm-surge/ })).toBeInTheDocument();
  });

  it("goes from the listing to the downloaded file, and pays nothing before the file is there", async () => {
    const user = userEvent.setup();
    const saved = vi.spyOn(browserCrypto, "download").mockImplementation(() => {});
    const { unmount } = render(<ListingView id="ltpl_1" />);
    expect(await screen.findByText("Has at least 120 rows")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Ask for the file" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalled());
    const id = String(nav.push.mock.calls[0]![0]).split("/").pop()!;
    unmount();

    const first = render(<PurchaseView id={id} />);
    expect(await screen.findByText(/Waiting for Sofía/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Pay/ })).toBeNull();
    first.unmount();
    mockPartnerMoves();
    render(<PurchaseView id={id} />);
    await user.click(await screen.findByRole("button", { name: /^Pay 240\.00\sEUR$/ }));
    await user.click(screen.getByRole("button", { name: /^Yes, pay 240\.00\sEUR$/ }));
    await user.click(await screen.findByRole("button", { name: "Check the claims" }));
    await user.click(screen.getByRole("button", { name: "Check and settle" }));
    await user.click(await screen.findByRole("button", { name: "Download the file" }));
    await waitFor(() => expect(saved).toHaveBeenCalled());
    expect(saved.mock.calls[0]![1]).toBe("samples.csv");
    expect(await screen.findByRole("button", { name: "Download again" })).toBeInTheDocument();
    expect(screen.getAllByText("Passed")).toHaveLength(4);
  });

  it("never saves a file that is not the one that was checked", async () => {
    const key = await crypto.subtle.importKey("raw", new Uint8Array(32), { name: "AES-GCM" }, false, ["encrypt"]);
    const iv = new Uint8Array(12);
    const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode("other")));
    const blob = new Blob([iv, ct]);
    const k64 = btoa(String.fromCharCode(...new Uint8Array(32)));
    await expect(openPackage(blob, k64, SAMPLE_SHA)).rejects.toThrow(/not the file that was checked/);
    await expect(openPackage(blob.slice(0, 20), k64, SAMPLE_SHA)).rejects.toBeInstanceOf(WrongFile);
    expect(safeName("../../etc/pass\u0000wd")).toBe("_.._etc_pass_wd");
    expect(safeName("...")).toBe("file");
  });

  it("says what a failed check meant", async () => {
    render(<PurchaseView id="ltpp_3" />);
    expect(await screen.findByText(/One claim did not pass. Your payment of 650\.00\sUSD goes back to your card/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Cancel this purchase|Stop/ })).toBeNull();
  });

  it("cancels before paying", async () => {
    const user = userEvent.setup();
    render(<PurchaseView id="ltpp_1" />);
    await user.click(await screen.findByRole("button", { name: "Cancel this purchase" }));
    await user.click(screen.getByRole("button", { name: "Cancel it" }));
    expect(await screen.findByRole("heading", { name: "Cancelled" })).toBeInTheDocument();
  });
});

describe("selling", () => {
  it("lists a file from what is in it, and refuses a claim the file does not keep", async () => {
    const user = userEvent.setup();
    const sent = vi.spyOn(lookThenPay, "create");
    render(<ListingForm />);
    await user.upload(await screen.findByLabelText("Choose the file you sell"), csv());
    expect(await screen.findByText(/CSV table, 120 rows, 5 columns/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Has at least 120 rows/ }));
    await user.click(screen.getByRole("button", { name: "Write a claim" }));
    await user.type(screen.getByLabelText("Number of rows"), "500");
    await user.click(screen.getByRole("button", { name: "Add this claim" }));
    expect(screen.getByText(/does not keep one of these claims/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Title"), "North Sea hauls");
    await user.type(screen.getByLabelText("Price"), "180");
    await user.click(screen.getByRole("checkbox", { name: /right to sell/ }));
    await user.click(screen.getByRole("button", { name: "Put it on the market" }));
    expect(sent).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Remove: Has at least 500 rows" }));
    await user.click(screen.getByRole("button", { name: "Put it on the market" }));
    await waitFor(() => expect(nav.replace).toHaveBeenCalled());
    expect(sent.mock.calls[0]![0]).toMatchObject({ title: "North Sea hauls", price_minor: 18_000, currency: "USD", artifact_sha256: SAMPLE_SHA,
      descriptor: { file_name: "samples.csv", format: "csv" }, assertions: [{ kind: "row_count_at_least", params: { min: 120 } }] });
  });

  it("names the first thing that is missing", async () => {
    const user = userEvent.setup();
    render(<ListingForm />);
    await user.click(await screen.findByRole("button", { name: "Put it on the market" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose the file first.");
  });

  it("hands over the listed file, encrypted, and refuses another one", async () => {
    const user = userEvent.setup();
    const up = vi.spyOn(lookThenPay, "upload");
    render(<PurchaseView id="ltpp_2" />);
    const input = await screen.findByLabelText("Choose samples.csv");
    await user.upload(input, new File(["something else"], "samples.csv"));
    await user.click(screen.getByRole("button", { name: "Encrypt and hand over" }));
    expect(await screen.findByText(/This is not the file you listed/)).toBeInTheDocument();
    expect(up).not.toHaveBeenCalled();
    await user.upload(input, csv());
    await user.click(screen.getByRole("button", { name: "Encrypt and hand over" }));
    expect(await screen.findByRole("heading", { name: /Waiting for Lin Haoran to pay/ })).toBeInTheDocument();
    const cipher = up.mock.calls[0]![1];
    expect(cipher.size).toBe(sampleCsv().length + 28);
    expect(screen.getByRole("link", { name: "Set it up on the Deal Card" })).toHaveAttribute("href", "/escrow/deal_ltpp_2");
  });

  it("takes a listing off the market", async () => {
    const user = userEvent.setup();
    render(<ListingView id="ltpl_4" />);
    await user.click(await screen.findByRole("button", { name: "Take off the market" }));
    await user.click(screen.getByRole("button", { name: "Take it off" }));
    expect(await screen.findByRole("button", { name: "List it again" })).toBeInTheDocument();
  });
});

it("sends large files in pieces the server accepts", async () => {
  const { http } = await import("@/lib/api/http");
  const pieces: string[] = [];
  vi.spyOn(http, "upload").mockImplementation(async (p, f) => { pieces.push(`${p.split("?")[1]} ${(f as Blob).size}`); return {} as never; });
  await lookThenPay.upload("ltpp_2", new Blob([new Uint8Array(25)]), 10);
  expect(pieces).toEqual(["offset=0 10", "offset=10 10", "offset=20 5"]);
});

it("links a notification to its purchase", () => {
  expect(notificationLink({ id: "n", kind: "lookthenpay.deposited", title: "", data: { purchase_id: "ltpp_1" }, read: false } as never)).toBe("/look-then-pay/purchases/ltpp_1");
});

it("has no accessibility problems a machine can find", async () => {
  for (const ui of [<ListingView key="l" id="ltpl_1" />, <PurchaseView key="p" id="ltpp_1" />, <PurchaseView key="h" id="ltpp_2" />, <ListingForm key="f" id="ltpl_4" />]) {
    const { container, unmount } = render(ui);
    await waitFor(() => expect(within(container).queryAllByRole("button").length).toBeGreaterThan(0));
    await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
    expect(await axeViolations(container)).toEqual([]);
    unmount();
  }
});
