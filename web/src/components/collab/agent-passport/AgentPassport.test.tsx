// Agent Passport: my agents, allowance, approvals, terms and checking one, on the in-memory mock.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { agentIdInLink, money, parseMoney, passport } from "@/lib/api/passport";
import { resetMock } from "@/lib/api/mock/router";
import { featureBySlug } from "@/lib/features";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { AgentPassport } from "./AgentPassport";
import { inCurrency } from "./AllowanceEditor";
import { why } from "./Approvals";
import { checkInput } from "./CheckPassport";
import { toOffers } from "./TermsEditor";

const user = userEvent.setup();
beforeEach(() => { resetMock(); setMockMode(true); });
afterEach(() => { vi.restoreAllMocks(); setMockMode(null); });

const card = async (name: string) => (await screen.findByRole("heading", { name, level: 2 })).closest("li")!;

describe("small rules", () => {
  it("reads and writes money without rounding", () => {
    expect(["12", "12.5", "12,50", " 0.07 "].map(parseMoney)).toEqual([1200, 1250, 1250, 7]);
    for (const bad of ["", "-1", "1.234", "abc", "1e3", "$5"]) expect(parseMoney(bad)).toBeNull();
    expect(money(1205, "CAD")).toBe("12.05\u00a0CAD");
  });
  it("only reads links that lead to this Agora", () => {
    const api = "https://api.example.test";
    expect(agentIdInLink(`${api}/v1/passport/ag_1?format=html`, api)).toBe("ag_1");
    expect(agentIdInLink("https://evil.test/v1/passport/ag_1", api)).toBe("elsewhere");
    expect(agentIdInLink(`${api}/v1/passport/%E0%A4%A`, api)).toBeNull();
    expect(agentIdInLink("{}", api)).toBeNull();
  });
  it("moves escrow purposes to the new currency and leaves others", () => {
    expect(inCurrency("escrow:dataset:USD", "EUR")).toBe("escrow:dataset:EUR");
    expect(inCurrency("secondopinion", "EUR")).toBe("secondopinion");
  });
  it("explains each refusal in words", () => {
    expect(why("above the daily limit: a human must approve")).toMatch(/limit for the day/);
    expect(why("the allowance is in USD: a human must approve")).toMatch(/another currency/);
    expect(why(null)).toMatch(/outside your allowance/);
  });
  it("turns rows into offers, keeping limits it does not show", () => {
    const row = { key: 0, what: " Review ", details: "", price: "20", currency: "USD", hours: 72, perWeek: "", limits: { max_per_week: 3, max_pages: 9 } };
    expect(toOffers([row])).toEqual([{ request_type: "Review", description: "", price_minor: 2000, currency: "USD", response_hours: 72, limits: { max_pages: 9 } }]);
    expect(toOffers([{ ...row, what: "" }])).toMatch(/Request 1/);
    expect(toOffers([{ ...row, price: "x" }])).toMatch(/price/);
    expect(toOffers([{ ...row, perWeek: "0" }])).toMatch(/per week/);
  });
  it("keeps its place in the registry", () => expect(featureBySlug("agent-passport")).toMatchObject({ custom: true, module: "passport" }));
});

describe("my agents", () => {
  it("shows the public view, withdraws after a question, and shares again", async () => {
    render(<AgentPassport />);
    const c = await card("Scout");
    await user.click(within(c).getByRole("button", { name: "Passport" }));
    expect(await within(c).findByText("What it can never do")).toBeInTheDocument();
    expect(within(c).getByText(/Only you see which groups: Bayesian ecology/)).toBeInTheDocument();
    const withdraw = vi.spyOn(passport, "withdraw");
    await user.click(within(c).getByRole("button", { name: "Withdraw passport" }));
    expect(withdraw).not.toHaveBeenCalled();
    await user.click(within(c).getByRole("button", { name: "Withdraw it" }));
    await user.click(await within(await card("Scout")).findByRole("button", { name: "Share it again" }));
    await waitFor(async () => expect(within(await card("Scout")).getByText(/Passport is public/)).toBeInTheDocument());
  });
  it("does not send the owner to decide for an agent that is stopped", async () => {
    const o = await passport.agents();
    vi.spyOn(passport, "agents").mockResolvedValue({ ...o, agents: [{ ...o.agents[0]!, status: "revoked", passport_state: "stopped", approvals_waiting: 1 }] });
    render(<AgentPassport />);
    expect(within(await card(o.agents[0]!.name)).queryByText(/waiting for you/)).not.toBeInTheDocument();
  });
  it("switches the owner to the pen name in the preview", async () => {
    render(<AgentPassport />);
    const c = await card("Scout");
    await user.click(within(c).getByRole("button", { name: "Passport" }));
    await user.click(await within(c).findByRole("radio", { name: /My pen name/ }));
    expect(await within(c).findByText("Quark")).toBeInTheDocument();
  });
  it("gives an amount back once", async () => {
    render(<AgentPassport />);
    const c = await card("Scout");
    await user.click(within(c).getByRole("button", { name: "Payments" }));
    await user.click(await within(c).findByRole("button", { name: "Give back" }));
    await user.click(within(c).getByRole("button", { name: "Give it back" }));
    expect(await within(c).findByText(/Given back/)).toBeInTheDocument();
    expect(within(c).queryByRole("button", { name: "Give back" })).toBeNull();
  });
  it("offers the way in when there are no agents, and a retry when loading fails", async () => {
    vi.spyOn(passport, "agents").mockResolvedValueOnce({ pen_name: null, agents: [] });
    const { unmount } = render(<AgentPassport />);
    expect(await screen.findByRole("link", { name: "Connect your AI" })).toHaveAttribute("href", "/connect-ai");
    unmount();
    vi.spyOn(passport, "agents").mockRejectedValueOnce(new ApiError(500, "Server is down"));
    render(<AgentPassport />);
    expect(await screen.findByText(/Server is down/)).toBeInTheDocument();
  });
});

describe("allowance", () => {
  async function openEditor() {
    render(<AgentPassport />);
    const c = await card("Ada's helper");
    await user.click(within(c).getByRole("button", { name: "Allowance" }));
    return within(await within(c).findByRole("form", { name: /Allowance for/ }));
  }
  it("says what is missing before it saves anything", async () => {
    const f = await openEditor();
    const save = vi.spyOn(passport, "setAllowance");
    const press = () => user.click(f.getByRole("button", { name: "Save allowance" }));
    await press();
    expect(f.getByRole("alert")).toHaveTextContent(/as an amount/);
    await user.type(f.getByLabelText(/For one payment/), "50");
    await user.type(f.getByLabelText(/For one day/), "20");
    await user.type(f.getByLabelText(/For one month/), "100");
    await press();
    expect(f.getByRole("alert")).toHaveTextContent(/cannot be above/);
    await user.clear(f.getByLabelText(/For one payment/));
    await user.type(f.getByLabelText(/For one payment/), "10.50");
    await press();
    expect(f.getByRole("alert")).toHaveTextContent(/at least one thing/);
    await user.click(f.getByRole("checkbox", { name: "Deals for datasets" }));
    await press();
    expect(f.getByRole("alert")).toHaveTextContent(/who it may pay/);
    expect(save).not.toHaveBeenCalled();
    await chooseOption(f.getByRole("combobox", { name: "Currency" }), "EUR", user);
    await user.click(f.getByRole("radio", { name: "Anyone on Agora" }));
    await press();
    await waitFor(() => expect(save).toHaveBeenCalledWith("ag_helper", { per_tx_minor: 1050, per_day_minor: 2000, per_month_minor: 10000, currency: "EUR",
      purposes: ["escrow:dataset:EUR"], counterparties: null, enabled: true }));
    expect(await within(await card("Ada's helper")).findByText(/May spend up to 10\.50\sEUR/)).toBeInTheDocument();
  });
  it("shows the server's refusal and keeps what was typed", async () => {
    const f = await openEditor();
    vi.spyOn(passport, "setAllowance").mockRejectedValueOnce(new ApiError(403, "This needs an adult account"));
    for (const l of [/For one payment/, /For one day/, /For one month/]) await user.type(f.getByLabelText(l), "5");
    await user.click(f.getByRole("checkbox", { name: "Deals for datasets" }));
    await user.click(f.getByRole("radio", { name: "Anyone on Agora" }));
    await user.click(f.getByRole("button", { name: "Save allowance" }));
    expect(await f.findByRole("alert")).toHaveTextContent("This needs an adult account");
    expect(f.getByLabelText(/For one day/)).toHaveValue("5");
  });
});

describe("approvals", () => {
  it("approves once after a question, can take it back, and sends expert answers to their own screen", async () => {
    render(<AgentPassport start="approvals" />);
    const box = within((await screen.findByRole("heading", { name: "Waiting for you" })).closest("section")!);
    expect(await box.findByRole("link", { name: "Second Opinion" })).toHaveAttribute("href", "/second-opinion");
    expect(box.getAllByRole("button", { name: "Approve" })).toHaveLength(1);
    const approve = vi.spyOn(passport, "approve");
    await user.click(box.getByRole("button", { name: "Approve" }));
    expect(approve).not.toHaveBeenCalled();
    await user.click(box.getByRole("button", { name: "Approve once" }));
    expect(approve).toHaveBeenCalledWith("spa_1");
    await user.click(await screen.findByRole("button", { name: "Take back" }));
    expect(await screen.findByText(/You said no/, { selector: "li p" })).toBeInTheDocument();
  });
  it("shows a refusal and loads the list again", async () => {
    render(<AgentPassport start="approvals" />);
    vi.spyOn(passport, "reject").mockRejectedValueOnce(new ApiError(409, "already decided"));
    const again = vi.spyOn(passport, "waiting");
    await user.click(await screen.findByRole("button", { name: /Say no to 80\.00\sUSD/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already decided");
    await waitFor(() => expect(again).toHaveBeenCalled());
  });
});

describe("terms", () => {
  it("publishes for one of my agents, then takes the card down", async () => {
    render(<AgentPassport start="terms" />);
    await chooseOption(await screen.findByRole("combobox", { name: "Card for" }), "agent:ag_scout", user);
    const form = await screen.findByRole("form", { name: "Card for Scout" });
    await user.click(within(form).getByRole("button", { name: "Publish" }));
    expect(within(form).getByRole("alert")).toHaveTextContent(/Request 1/);
    const publish = vi.spyOn(passport, "publishTerms");
    await user.type(within(form).getByLabelText("What they can ask for"), "A literature search");
    await user.type(within(form).getByLabelText("Price"), "4");
    await user.click(within(form).getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(publish).toHaveBeenCalledWith("agent", "ag_scout", [{ request_type: "A literature search", description: "", price_minor: 400, currency: "USD", response_hours: 72, limits: {} }]));
    await user.click(await screen.findByRole("button", { name: "Take down" }));
    await user.click(screen.getByRole("button", { name: "Take it down" }));
    expect(await screen.findByText(/Not published. Your last card is kept/)).toBeInTheDocument();
  });
  it("reads a connection's card and says when there is none", async () => {
    render(<AgentPassport start="terms" />);
    const who = await screen.findByRole("combobox", { name: "Person or group" });
    const get = vi.spyOn(passport, "terms").mockRejectedValueOnce(new ApiError(404, "no standing terms"));
    await user.click(who);
    const values = screen.getAllByRole("option").map((o) => o.dataset.value!).filter(Boolean);
    await chooseOption(who, values[0]!, user);
    expect(await screen.findByText("No card is published there.")).toBeInTheDocument();
    get.mockResolvedValueOnce({ subject_kind: "user", subject_id: "x", offers: [{ request_type: "Proof check", description: "", price_minor: 0, currency: "USD", response_hours: 48, limits: {} }], updated_at: "2026-01-01T00:00:00Z", notice: "Not a contract." });
    await chooseOption(who, values[1] ?? values[0]!, user);
    if (values.length > 1) expect(await screen.findByText("Proof check")).toBeInTheDocument();
  });
});

describe("check one", () => {
  const paste = async (text: string) => {
    const box = screen.getByLabelText("Passport link or signed copy");
    await user.clear(box);
    if (text) { await user.click(box); await user.paste(text); }
    await user.click(screen.getByRole("button", { name: "Check" }));
  };
  it("gives a plain verdict for a good, a changed and a withdrawn copy", async () => {
    render(<AgentPassport start="check" />);
    const doc = await passport.get("ag_scout");
    await paste(JSON.stringify(doc));
    expect(await screen.findByRole("heading", { name: "Real, and it still counts" })).toHaveFocus();
    await paste(JSON.stringify({ ...doc, name: "Someone else" }));
    expect(await screen.findByRole("heading", { name: "Do not trust this" })).toBeInTheDocument();
    expect(screen.queryByText("Someone else", { selector: "h3" })).toBeNull();
    await passport.withdraw("ag_scout");
    await paste(JSON.stringify(doc));
    expect(await screen.findByRole("heading", { name: "Real, but it no longer counts" })).toBeInTheDocument();
  });
  it("takes a file", async () => {
    render(<AgentPassport start="check" />);
    const file = new File([JSON.stringify(await passport.get("ag_scout"))], "agent-passport.json", { type: "application/json" });
    await user.upload(screen.getByLabelText("Or choose the file you were sent"), file);
    expect(await screen.findByRole("heading", { name: "Real, and it still counts" })).toBeInTheDocument();
  });
  it("explains what cannot be checked", async () => {
    render(<AgentPassport start="check" />);
    await paste("");
    expect(await screen.findByRole("alert")).toHaveTextContent(/Paste a passport link/);
    await paste("hello");
    expect(await screen.findByRole("alert")).toHaveTextContent(/not a passport link/);
    await expect(checkInput("https://evil.test/v1/passport/ag_scout")).rejects.toThrow(/does not lead to Agora/);
    await expect(checkInput("[1]")).rejects.toThrow(/not an Agora passport/);
  });
});

it("has no accessibility problems on any tab", async () => {
  const { container } = render(<AgentPassport />);
  const c = await card("Scout");
  await user.click(within(c).getByRole("button", { name: "Passport" }));
  await within(c).findByText("What it can never do");
  expect(await axeViolations(container)).toEqual([]);
  await user.click(within(c).getByRole("button", { name: "Allowance" }));
  await within(c).findByRole("form");
  expect(await axeViolations(container)).toEqual([]);
  for (const [tab, seen] of [[/Approvals/, "Waiting for you"], [/Terms/, /What other people/], [/^Check$/, null]] as const) {
    await user.click(screen.getByRole("tab", { name: tab }));
    if (seen) await screen.findByRole("heading", { name: seen });
    await waitFor(() => expect(container.querySelector(".skeleton, [aria-busy=true]")).toBeNull());
    expect(await axeViolations(container)).toEqual([]);
  }
}, 30_000);
