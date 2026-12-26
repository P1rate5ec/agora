// The Deal Card for every side: what it says, what each button sends, and what it asks before money moves.
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { escrow, type Deal } from "@/lib/api/escrow";
import { DealCard } from "../DealCard";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/escrow", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });

const user = userEvent.setup();
const gone = vi.fn();
function Host({ first }: { first: Deal }) {
  const [d, setD] = useState(first);
  return <DealCard deal={d} onChange={setD} onGone={gone} />;
}
async function show(id: string, change: Partial<Deal> = {}) {
  render(<Host first={{ ...(await escrow.get(id)), ...change }} />);
  return screen.getByRole("article", { name: "Deal Card" });
}
const sheet = () => screen.getByRole("dialog");
const press = (name: string | RegExp, where: HTMLElement = document.body) => user.click(within(where).getByRole("button", { name }));
const region = (name: string | RegExp) => screen.getByRole("region", { name });
const next = () => document.querySelector(".esc-next")!;

describe("before payment", () => {
  it("shows every term with names, never ids", async () => {
    const card = await show("deal_1");
    for (const k of ["Buyer", "Seller", "What is delivered", "Price", "Agora's fee", "Payment", "Deliver by", "Review time", "Licence"]) expect(within(card).getByText(k)).toBeInTheDocument();
    expect(card).toHaveTextContent("Grace Lindqvist (signed)");
    expect(card).toHaveTextContent("Card: payment on acceptance");
    expect(card.textContent).not.toMatch(/u_grace|u_ada|u_lin/);
    expect(within(card).getByRole("note")).toHaveTextContent(/not legal/);
  });

  it("signs only after the terms were read, with the version on the screen", async () => {
    const sign = vi.spyOn(escrow, "sign");
    const digest = (await escrow.get("deal_1")).terms_digest;
    await show("deal_1");
    expect(next()).toHaveTextContent("Read the terms and sign");
    await press("Sign the terms");
    expect(within(sheet()).getByRole("button", { name: "Sign" })).toBeDisabled();
    await user.click(within(sheet()).getByRole("checkbox"));
    await press("Sign", sheet());
    await waitFor(() => expect(sign).toHaveBeenCalledWith("deal_1", digest));
    expect(await screen.findByRole("region", { name: /^Pay / })).toBeInTheDocument();
    expect(next()).toHaveTextContent("Pay to start the work");
  });

  it("says where the group's vote on paying stands, not to open one that has passed", async () => {
    const group = { state: "accepted", your_role: "buyer", buyer_group_id: "g_soil", arbiter: null } as Partial<Deal>;
    await show("deal_1", { ...group, funding_vote: { id: "p1", status: "passed", fits: true } });
    expect(next()).toHaveTextContent("The group agreed: pay to start the work");
    document.body.innerHTML = "";
    await show("deal_1", { ...group, funding_vote: { id: "p1", status: "open", fits: true } });
    expect(next()).toHaveTextContent("Your group is voting on the payment");
    document.body.innerHTML = "";
    await show("deal_1", { ...group, funding_vote: { id: "p1", status: "passed", fits: false } }); // the terms changed since
    expect(next()).toHaveTextContent("Open a vote on this deal");
  });

  it("shows the exact difference after the other side changed the terms", async () => {
    await show("deal_changed");
    const g = screen.getByRole("group", { name: "Last change" });
    expect(g).toHaveTextContent("The buyer changed the terms");
    expect(g).toHaveTextContent(/Total price.*250\.00.*300\.00/);
    expect(g).toHaveTextContent(/Step 1: description.*Written review.*30 minute call/);
  });

  it("suggests a change: a wrong sum is refused, a right one is sent and both sign again", async () => {
    const change = vi.spyOn(escrow, "changeTerms");
    await show("deal_1");
    await press("Suggest a change");
    const form = within(sheet());
    const price = form.getAllByLabelText("Price in USD")[1]!;
    await user.clear(price);
    await user.type(price, "900");
    expect(form.getByText(/100\.00\s[A-Z]{3} too much/)).toBeInTheDocument();
    await user.click(form.getByRole("button", { name: "Save the terms" }));
    expect(change).not.toHaveBeenCalled();
    const total = form.getByLabelText(/Agreed total/);
    await user.clear(total);
    await user.type(total, "1300");
    await user.click(form.getByRole("button", { name: "Save the terms" }));
    await waitFor(() => expect(change).toHaveBeenCalled());
    expect(change.mock.calls[0]![1].milestones!.map((m) => m.amount_minor)).toEqual([40000, 90000]);
    expect(change.mock.calls[0]![1].card!.expertise).toEqual(["R", "lme4"]);
    expect(await screen.findByRole("group", { name: "Last change" })).toHaveTextContent("You changed the terms");
    expect(screen.getByRole("article")).not.toHaveTextContent("(signed)");
  });

  it("cancels only after a second question", async () => {
    const cancel = vi.spyOn(escrow, "cancel");
    await show("deal_1");
    await press("Cancel the deal");
    expect(cancel).not.toHaveBeenCalled();
    await user.type(within(sheet()).getByLabelText(/Reason/), "We found the data");
    await press("Cancel the deal", sheet());
    await waitFor(() => expect(cancel).toHaveBeenCalledWith("deal_1", "We found the data"));
    await waitFor(() => expect(next()).toHaveTextContent("This deal was cancelled"));
    expect(screen.queryByRole("button", { name: "Sign the terms" })).toBeNull();
  });

  it("keeps the sheet open and says why when the server refuses", async () => {
    vi.spyOn(escrow, "cancel").mockRejectedValue(new Error("the deal was paid in the meantime"));
    await show("deal_1");
    await press("Cancel the deal");
    await press("Cancel the deal", sheet());
    expect(await screen.findAllByText("the deal was paid in the meantime")).not.toHaveLength(0);
    expect(sheet()).toBeInTheDocument();
  });
});

describe("paying", () => {
  it("card: opens the partner's page", async () => {
    await show("deal_1", { state: "accepted", buyer_signed: true });
    vi.spyOn(escrow, "fund").mockResolvedValue({ deal_id: "deal_1", state: "accepted", rail: "card", amount_minor: 1, currency: "USD", checkout_url: "https://pay.example.invalid/1" });
    vi.spyOn(escrow, "get").mockResolvedValue({ ...(await escrow.get("deal_1")), state: "accepted" });
    await press("Pay by card");
    expect(await screen.findByRole("link", { name: "Open the payment page" })).toHaveAttribute("href", "https://pay.example.invalid/1");
  });

  it("waits for the arbiter before anyone can pay", async () => {
    await show("deal_1", { state: "accepted", buyer_signed: true, arbiter: { user_id: "u_lin", status: "nominated" } });
    expect(next()).toHaveTextContent("Waiting for the arbiter");
    expect(screen.getByRole("button", { name: "Pay by card" })).toBeDisabled();
  });

  it("group: asks for the vote, and pays with it only when it passed", async () => {
    const vote = vi.spyOn(escrow, "fundingVote"), fund = vi.spyOn(escrow, "fund");
    const card = await show("deal_group");
    expect(within(card).queryByRole("button", { name: /Pay from/ })).toBeNull();
    await press("Open the group vote");
    expect(vote).toHaveBeenCalledWith("deal_group");
    expect(await screen.findByText(/The vote is open/)).toBeInTheDocument();
    await press("Check again");
    await user.click(await screen.findByRole("button", { name: "Pay from the group's wallet" }));
    expect(sheet()).toHaveTextContent(/600\.00\sUSD leaves the wallet of Bayesian Methods/);
    await press(/^Pay 600\.00\sUSD$/, sheet());
    await waitFor(() => expect(fund).toHaveBeenCalledWith("deal_group", expect.stringMatching(/^vote_/)));
    await waitFor(() => expect(next()).toHaveTextContent("Waiting for the seller's delivery"));
  });

  it("group: a vote on older terms does not count", async () => {
    await show("deal_group", { funding_vote: { id: "v1", status: "passed", fits: false } });
    expect(region(/pays/)).toHaveTextContent("The terms changed after the last vote");
    expect(screen.queryByRole("button", { name: /Pay from/ })).toBeNull();
  });

  it("Bitcoin: fixes the deal first, then shows the address, a payment code and the exact amount", async () => {
    await show("deal_btc");
    expect(screen.queryByTestId("deposit-address")).toBeNull();
    await press("Show the deposit address");
    const address = (await screen.findByTestId("deposit-address")).textContent;
    expect(region("Send 0.00250000 BTC")).toHaveTextContent(address!);
    expect(screen.getByRole("img", { name: /QR code/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Suggest a change" })).toBeNull();
    await press("Check for the deposit");
    expect(await screen.findByText(/nothing has arrived yet/)).toBeInTheDocument();
    await press("Check for the deposit");
    await waitFor(() => expect(next()).toHaveTextContent("Waiting for the seller's delivery"));
  });

  it("Bitcoin: refuses a private-looking key and sends a public one with the address", async () => {
    const set = vi.spyOn(escrow, "setPubkey");
    await show("deal_btc", { pubkeys: { buyer: null, seller: null, arbiter: null }, address: null });
    await user.type(screen.getByLabelText("Public key"), "L1aW4aubDFB7yfras2S1mN3bqg9nwySY8nkoLmJebSLD5BWv3ENZ");
    expect(screen.getByText(/A public key has 66 characters/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Register key" })).toBeDisabled();
    await user.clear(screen.getByLabelText("Public key"));
    await user.type(screen.getByLabelText("Public key"), "02" + "ab".repeat(32));
    await user.type(screen.getByLabelText("Refund address"), "bcrt1qxyz");
    await press("Register key");
    await waitFor(() => expect(set).toHaveBeenCalledWith("deal_btc", "02" + "ab".repeat(32), "bcrt1qxyz"));
  });
});

describe("work", () => {
  it("the buyer sees what is paid before approving, and the deal finishes", async () => {
    const approve = vi.spyOn(escrow, "approve");
    await show("deal_review");
    expect(next()).toHaveTextContent(/If you say nothing until .*, the seller is paid/);
    await press("Approve step 2 and pay");
    expect(sheet()).toHaveTextContent(/To the seller\D*450\.00/);
    expect(sheet()).toHaveTextContent(/billed to the seller separately\D*13\.50/);
    await press(/^Accept and pay/, sheet());
    await waitFor(() => expect(approve).toHaveBeenCalledWith("deal_review", "rv_2"));
    await waitFor(() => expect(next()).toHaveTextContent("This deal is finished"));
    expect(await screen.findByRole("list", { name: "Money movements" })).toHaveTextContent(/Paid to the seller/);
  });

  it("the buyer sends a delivery back with what is missing", async () => {
    const ask = vi.spyOn(escrow, "requestChanges");
    await show("deal_review");
    await press("Ask for changes to step 2");
    expect(within(sheet()).getByRole("button", { name: "Send back" })).toBeDisabled();
    await user.type(within(sheet()).getByRole("textbox"), "Two photos are doubled");
    await press("Send back", sheet());
    await waitFor(() => expect(ask).toHaveBeenCalledWith("deal_review", "rv_2", "Two photos are doubled"));
    expect(await screen.findByText(/Two photos are doubled/)).toBeInTheDocument();
  });

  it("the seller delivers with a note and fingerprints, no file leaves the device", async () => {
    const deliver = vi.spyOn(escrow, "deliver");
    await show("deal_work");
    expect(screen.getByText(/March 2024 is missing/)).toBeInTheDocument();
    await press("Deliver again step 1");
    await user.type(within(sheet()).getByLabelText(/What you delivered/), "Fixed file in our chat");
    await user.upload(within(sheet()).getByLabelText(/Files/), new File(["abc"], "series.csv"));
    expect(await within(sheet()).findByText("series.csv")).toBeInTheDocument();
    await press("Mark as delivered", sheet());
    await waitFor(() => expect(deliver).toHaveBeenCalledWith("deal_work", "wk_1", "Fixed file in our chat", ["ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"]));
  });

  it("a stopped payment can be sent again, to the same place", async () => {
    const retry = vi.spyOn(escrow, "retryPayout");
    await show("deal_failed");
    expect(next()).toHaveTextContent("A payment stopped");
    await press("Send the payment of step 1 again");
    expect(sheet()).toHaveTextContent("nobody can change the destination here");
    await press("Send again", sheet());
    await waitFor(() => expect(retry).toHaveBeenCalledWith("deal_failed", "fl_1"));
  });

  it("Bitcoin: takes the signed payment back and settles with the second signature", async () => {
    const sign = vi.spyOn(escrow, "signSpend");
    await show("deal_cosign");
    const box = region("Payment for accepted work");
    expect(box).toHaveTextContent("To the seller0.00484600 BTC");
    expect(box).toHaveTextContent("Signed: the buyer");
    expect(within(box).getByRole("button", { name: "Send my signature" })).toBeDisabled();
    await user.type(within(box).getByLabelText(/Signed payment/), "cHNidP8BAA==");
    await press("Send my signature", box);
    await waitFor(() => expect(sign).toHaveBeenCalledWith("deal_cosign", "sp_mock1", "cHNidP8BAA=="));
    await waitFor(() => expect(next()).toHaveTextContent("This deal is finished"));
  });

  it("moves nothing while the buyer's bank reviews the payment", async () => {
    const card = await show("deal_review", { contested: true });
    expect(next()).toHaveTextContent("The buyer's bank is reviewing");
    for (const n of [/Approve/, /Ask for changes/, "Open a dispute", "Offer to end the deal"]) expect(within(card).queryByRole("button", { name: n })).toBeNull();
  });
});

describe("dispute", () => {
  it("opens one with a statement and evidence", async () => {
    const open = vi.spyOn(escrow, "dispute");
    await show("deal_review");
    await press("Open a dispute");
    expect(sheet()).toHaveTextContent("Nothing is paid or refunded from now on");
    await user.type(within(sheet()).getByLabelText("What went wrong"), "Half of the labels are empty");
    await user.upload(within(sheet()).getByLabelText(/Evidence/), new File(["abc"], "check.csv"));
    await within(sheet()).findByText("check.csv");
    await press("Open the dispute", sheet());
    await waitFor(() => expect(open).toHaveBeenCalledWith("deal_review", "Half of the labels are empty", [expect.stringMatching(/^ba7816bf/)]));
    expect(await screen.findByRole("region", { name: "Dispute" })).toHaveTextContent("Half of the labels are empty");
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  });

  it("shows an offer in exact amounts and accepts that offer only", async () => {
    const accept = vi.spyOn(escrow, "acceptOffer");
    await show("deal_split");
    const box = region("An offer to end this deal");
    expect(box).toHaveTextContent(/Back to the buyer\D*200\.00/);
    expect(box).toHaveTextContent(/To the seller\D*300\.00/);
    expect(box).toHaveTextContent(/billed to the seller separately\D*9\.00/);
    await press("Accept the offer", box);
    await press("Accept", sheet());
    await waitFor(() => expect(accept).toHaveBeenCalledWith("deal_split", "off_1"));
    await waitFor(() => expect(next()).toHaveTextContent("This deal is finished"));
  });

  it("the arbiter reads both sides, sees the sums and decides once", async () => {
    const decide = vi.spyOn(escrow, "arbiterDecide");
    const card = await show("deal_judge");
    expect(screen.getByRole("list", { name: "What was written" })).toHaveTextContent(/Only 210.*90 labels cannot be read/);
    for (const n of ["Offer to end the deal", "Add to the case", /Approve/]) expect(within(card).queryByRole("button", { name: n })).toBeNull();
    await user.click(screen.getByRole("radio", { name: "Divide" }));
    const share = screen.getByLabelText(/Share that goes back/);
    await user.clear(share);
    await user.type(share, "101");
    expect(screen.getByRole("button", { name: "Decide" })).toBeDisabled();
    await user.clear(share);
    await user.type(share, "30");
    expect(region("Your decision")).toHaveTextContent(/Back to the buyer\D*108\.00/);
    await press("Decide");
    await press("Decide for good", sheet());
    await waitFor(() => expect(decide).toHaveBeenCalledWith("deal_judge", "split", 3000));
  });

  it("an arbiter whose time ran out cannot decide any more", async () => {
    const d = await escrow.get("deal_judge");
    await show("deal_judge", { dispute: { ...d.dispute!, decider: "staff" } });
    expect(screen.queryByRole("region", { name: "Your decision" })).toBeNull();
    expect(region("Dispute")).toHaveTextContent("Agora staff, or a mediator they name, decide");
  });
});

describe("arbiter", () => {
  it("accepts with a key from their own wallet", async () => {
    const answer = vi.spyOn(escrow, "arbiterRespond");
    await show("deal_asked");
    expect(next()).toHaveTextContent("Will you be the arbiter?");
    await user.type(screen.getByLabelText("Your public key"), "02" + "ab".repeat(32));
    await press("Accept the arbiter role");
    await waitFor(() => expect(answer).toHaveBeenCalledWith("deal_asked", true, "02" + "ab".repeat(32)));
    expect(screen.queryByRole("button", { name: "Sign the terms" })).toBeNull();
  });

  it("leaves the page after declining", async () => {
    await show("deal_asked");
    await press("Decline");
    await press("Decline", sheet());
    await waitFor(() => expect(gone).toHaveBeenCalled());
  });

  it("draws three and lets a side strike one name", async () => {
    const strike = vi.spyOn(escrow, "strikeArbiter");
    await show("deal_changed");
    await press("Let Agora draw three");
    const g = await screen.findByRole("group", { name: "Drawn arbiters" });
    expect(within(g).getAllByRole("listitem")).toHaveLength(3);
    await press("Strike Noor Haddad", g);
    await press("Strike", sheet());
    await waitFor(() => expect(strike).toHaveBeenCalledWith("deal_changed", "u_noor"));
  });
});
