// The Idea Market, walked in the mock as originator, scorer and builder.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ideaMarket, type IdeaTerms } from "@/lib/api/ideamarket";
import { setMockMode } from "@/lib/api/http";
import { ideaMarketMock, mockBuilderMoves } from "@/lib/api/mock/ideamarket";
import { resetMock } from "@/lib/api/mock/router";
import { notificationLink } from "@/lib/api/notifications";
import { clearSession, devSession, setSession } from "@/lib/auth/session";
import { axeViolations } from "@/test/axe";
import { IdeaForm } from "../IdeaForm";
import { IdeaView } from "../IdeaView";
import { IdeaMarketTabs } from "../Market";
import { MatchView } from "../MatchView";
import { draftOf, readTerms, termLines } from "../TermsFields";
import { overlapWords } from "../words";

const nav = { push: vi.fn(), replace: vi.fn(), back: vi.fn(), tab: "" };
vi.mock("next/navigation", () => ({
  useRouter: () => nav, usePathname: () => "/idea-market", useSearchParams: () => new URLSearchParams(nav.tab ? { tab: nav.tab } : {}), useParams: () => ({}),
}));
beforeEach(() => { setMockMode(true); resetMock(); setSession(devSession("u_ada")); nav.tab = ""; nav.push.mockReset(); nav.replace.mockReset(); });
afterEach(() => { setMockMode(null); clearSession(); vi.restoreAllMocks(); });
const SECRET = /parity pattern in the margin/;

describe("the originator", () => {
  it("is warned when the teaser repeats the sealed text, and nothing is posted until they decide", async () => {
    const user = userEvent.setup();
    const sent = vi.spyOn(ideaMarket, "create");
    const done = vi.fn();
    render(<IdeaForm onDone={done} />);
    await user.type(screen.getByLabelText("Title"), "Kelp counter");
    await user.type(screen.getByLabelText("Teaser (public)"), "We count kelp by listening to the echo of a small buoy at night.");
    await user.type(screen.getByLabelText(/Fields, separated/), "Ecology");
    await user.type(screen.getByLabelText("Full idea (sealed)"), "The trick: count kelp by listening to the echo of a small buoy at night, at 40 kHz.");
    await user.click(screen.getByRole("button", { name: "Seal and keep private" }));
    expect(await screen.findByText(/repeats words of your sealed idea/)).toBeInTheDocument();
    expect(sent).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Seal and keep private" })).toBeDisabled();
    await user.clear(screen.getByLabelText("Teaser (public)"));
    await user.type(screen.getByLabelText("Teaser (public)"), "A cheap way to survey kelp forests.");
    await user.click(screen.getByRole("button", { name: "Seal and keep private" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(sent.mock.calls[0]![0]).toMatchObject({ fields: ["Ecology"], terms: { revenue_share_pct: 5, years: 5, amount_minor: null }, publish: false });
  });

  it("reads offers and notes, says yes, signs, and sees who opened the idea", async () => {
    const user = userEvent.setup();
    const first = render(<IdeaView id="idea_3" />);
    expect(await screen.findByText(/fouling on the window/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /Lin Haoran/ })).toHaveAttribute("href", "/idea-market/matches/match_1");
    first.unmount();
    const { unmount } = render(<MatchView id="match_1" />);
    await user.click(await screen.findByRole("button", { name: "Yes, go on to the agreement" }));
    const text = await screen.findByRole("region", { name: "Text of the agreement" });
    expect(text).toHaveTextContent("1,200.00 USD");
    expect(screen.getByRole("button", { name: "Sign the agreement" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this text/ }));
    await user.click(screen.getByRole("button", { name: "Sign the agreement" }));
    await user.click(screen.getByRole("button", { name: "Sign" }));
    expect(await screen.findByText(/You have signed\./)).toBeInTheDocument();
    unmount();
    mockBuilderMoves();
    render(<MatchView id="match_1" />);
    expect(await screen.findByRole("heading", { name: "Both of you have signed" })).toBeInTheDocument();
    expect(screen.getByText("Not yet")).toBeInTheDocument();
  });

  it("can say no, and can invite someone", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<MatchView id="match_1" />);
    await user.click(await screen.findByRole("button", { name: "No, thank you" }));
    await user.click(screen.getByRole("button", { name: "Yes, end it" }));
    expect(await screen.findByRole("heading", { name: "You said no" })).toBeInTheDocument();
    unmount();
    render(<IdeaView id="idea_3" />);
    await user.click(await screen.findByRole("button", { name: "Find people to invite" }));
    const people = await screen.findByRole("list", { name: "People you can invite" });
    await user.click(within(people).getAllByRole("button", { name: "Invite" })[0]!);
    expect(await screen.findByText("Invited")).toBeInTheDocument();
  });

  it("withdraws and puts the idea back", async () => {
    const user = userEvent.setup();
    render(<IdeaView id="idea_3" />);
    await user.click(await screen.findByRole("button", { name: "Withdraw" }));
    await user.click(screen.getByRole("button", { name: "Withdraw the idea" }));
    await user.click(await screen.findByRole("button", { name: "Put it back on the market" }));
    const go = screen.getByRole("button", { name: "Make it public" });
    expect(go).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this/ }));
    await user.click(go);
    expect(await screen.findByRole("button", { name: "Withdraw" })).toBeInTheDocument();
  });
});

describe("before anything is public", () => {
  const IDEA = { title: "Kelp counter", teaser: "A cheap way to survey kelp.", full_text: "Listen to the echo of a small buoy at 40 kHz.", fields: ["Ecology"] };

  it("a new idea is private, and posting it needs the box about patents", async () => {
    const user = userEvent.setup();
    const made = await ideaMarket.create(IDEA);
    expect(made.status).toBe("private");
    expect((await ideaMarket.list()).items.map((i) => i.id)).not.toContain(made.id);
    await expect(ideaMarket.publish(made.id, false)).rejects.toMatchObject({ status: 409 });
    expect(ideaMarketMock("GET", `/ideamarket/ideas/${made.id}`, undefined, "u_lin")).toMatchObject({ status: 404 });
    render(<IdeaView id={made.id} />);
    await user.click(await screen.findByRole("button", { name: "Post it on the market" }));
    expect(screen.getByRole("note", { name: "Before this becomes public" })).toHaveTextContent(/chance of a patent.*not legal advice/);
    expect(screen.getByRole("button", { name: "Make it public" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this/ }));
    await user.click(screen.getByRole("button", { name: "Make it public" }));
    expect(await screen.findByRole("button", { name: "Withdraw" })).toBeInTheDocument();
    expect((await ideaMarket.list()).items.map((i) => i.id)).toContain(made.id);
  });

  it("the form does not post without the box, also when public words change later", async () => {
    const user = userEvent.setup();
    const sent = vi.spyOn(ideaMarket, "create");
    const form = render(<IdeaForm onDone={() => {}} />);
    await user.type(screen.getByLabelText("Title"), IDEA.title);
    await user.type(screen.getByLabelText("Teaser (public)"), IDEA.teaser);
    await user.type(screen.getByLabelText(/Fields, separated/), "Ecology");
    await user.type(screen.getByLabelText("Full idea (sealed)"), IDEA.full_text);
    await user.click(screen.getByRole("radio", { name: /Post it on the Idea Market/ }));
    await user.click(screen.getByRole("button", { name: "Seal and post" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/tick the box/);
    expect(sent).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this/ }));
    await user.click(screen.getByRole("button", { name: "Seal and post" }));
    await waitFor(() => expect(sent).toHaveBeenCalled());
    expect(sent.mock.calls[0]![0]).toMatchObject({ publish: true, acknowledge_disclosure: true });
    form.unmount();

    const edit = vi.spyOn(ideaMarket, "edit");
    render(<IdeaForm was={await ideaMarket.get("idea_3")} onDone={() => {}} />);
    expect(screen.queryByRole("checkbox", { name: /I have read this/ })).toBeNull();
    await user.type(screen.getByLabelText("Teaser (public)"), " Now with sonar.");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(edit).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this/ }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(edit.mock.calls[0]![1]).toMatchObject({ acknowledge_disclosure: true }));
  });
});

describe("the builder", () => {
  it("offers, signs, reads the idea only then, checks overlap and pays the signed amount", async () => {
    const user = userEvent.setup();
    const idea = render(<IdeaView id="idea_1" />);
    await screen.findByText(/Sealed. It is opened to a builder/);
    expect(document.body.textContent).not.toMatch(SECRET);
    await user.type(await screen.findByLabelText("What you would bring"), "I print field books.");
    await user.click(screen.getByRole("button", { name: "I can build this" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalled());
    const id = String(nav.push.mock.calls[0]![0]).split("/").pop()!;
    idea.unmount();
    mockBuilderMoves();
    const m1 = render(<MatchView id={id} />);
    await user.click(await screen.findByRole("checkbox", { name: /I have read this text/ }));
    expect(document.body.textContent).not.toMatch(SECRET);
    expect(screen.queryByRole("form", { name: "Overlap check" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Sign the agreement" }));
    await user.click(screen.getByRole("button", { name: "Sign" }));
    await screen.findByText(/You have signed\./);
    m1.unmount();
    mockBuilderMoves();
    const m2 = render(<MatchView id={id} />);
    expect(await screen.findByText(/€500\.00 EUR/, { selector: "h2,h3,p,strong,span" })).toBeInTheDocument();
    const form = await screen.findByRole("form", { name: "Overlap check" });
    await user.type(within(form).getByRole("textbox"), "My 2024 notes on waterproof paper.");
    await user.click(within(form).getByRole("button", { name: "Run overlap check" }));
    expect(await screen.findByText(/does not describe the same core idea/)).toBeInTheDocument();
    m2.unmount();
    render(<IdeaView id="idea_1" />);
    expect(await screen.findByText(SECRET)).toBeInTheDocument();
  });

  it("answers an invitation and can step back", async () => {
    const user = userEvent.setup();
    render(<MatchView id="match_2" />);
    const yes = await screen.findByRole("button", { name: "I am interested" });
    expect(yes).toBeDisabled();
    await user.type(screen.getByRole("textbox"), "I run an editorial office.");
    await user.click(yes);
    await user.click(await screen.findByRole("button", { name: "Step back" }));
    await user.click(screen.getByRole("button", { name: "Yes, end it" }));
    expect(await screen.findByRole("heading", { name: "You stepped back" })).toBeInTheDocument();
  });

  it("changing the terms takes signatures back, and an old text cannot be signed", async () => {
    const user = userEvent.setup();
    await ideaMarket.accept("match_1");
    const before = await ideaMarket.match("match_1");
    render(<MatchView id="match_1" />);
    await user.click(await screen.findByRole("checkbox", { name: /I have read this text/ }));
    await ideaMarket.changeTerms("match_1", { ...(before.terms as IdeaTerms), revenue_share_pct: 2 }); // the other side, elsewhere
    await user.click(screen.getByRole("button", { name: "Sign the agreement" }));
    await user.click(screen.getByRole("button", { name: "Sign" }));
    await user.click(await screen.findByRole("button", { name: "Show the new text" }));
    await waitFor(() => expect(screen.getByRole("region", { name: "Text of the agreement" })).toHaveTextContent("2% of net revenue"));
    expect(screen.getByRole("checkbox", { name: /I have read this text/ })).not.toBeChecked();
    await ideaMarket.sign("match_1", (await ideaMarket.match("match_1")).agreement_sha256!);
    expect((await ideaMarket.changeTerms("match_1", before.terms as IdeaTerms)).owner_signed).toBe(false);
  });
});

describe("the scorer", () => {
  it("scores the teaser, removes the score and reports", async () => {
    const user = userEvent.setup();
    const reported = vi.spyOn(ideaMarket, "report");
    render(<IdeaView id="idea_1" />);
    const form = await screen.findByRole("form", { name: "Score this idea" });
    await user.click(within(form).getByRole("button", { name: "Send score" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Choose a number");
    for (const g of within(form).getAllByRole("radiogroup")) await user.click(within(g).getByRole("radio", { name: "4 of 5" }));
    await user.click(within(form).getByRole("button", { name: "Send score" }));
    expect(await screen.findByText(/From 3 members/)).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Remove my score" }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(await screen.findByText(/From 2 members/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Report/ }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getAllByRole("button", { name: /report/i }).at(-1)!);
    await waitFor(() => expect(reported).toHaveBeenCalled());
  });
});

it("shows every tab, and asks for the member's turn first", async () => {
  for (const [tab, text] of [["ideas", "Quieter lab fume hoods"], ["mine", "Plankton counts from ferry windows"], ["matches", "A calmer peer-review queue"]] as const) {
    nav.tab = tab === "ideas" ? "" : tab;
    const { unmount } = render(<IdeaMarketTabs />);
    expect(await screen.findByRole("link", { name: text })).toBeInTheDocument();
    if (tab === "matches") expect(screen.getAllByText("Your turn").length).toBeGreaterThan(0);
    unmount();
  }
});

it("reads and writes terms", () => {
  const d = draftOf(null);
  expect(readTerms({ ...d, amount: "250.5" })).toMatchObject({ revenue_share_pct: 5, years: 5, amount_minor: 25_050 });
  expect(readTerms({ ...d, pct: "0" })).toMatch(/above 0/);
  expect(readTerms({ ...d, amount: "10000.01" })).toMatch(/at most/);
  expect(readTerms({ ...d, mode: "credit" })).toMatch(/share of the credit/);
  expect(termLines(readTerms({ ...d, mode: "credit", share: "30" }) as IdeaTerms)).toEqual(["30% of the credit for the result to the originator", "No one-off payment"]);
  expect([overlapWords({ q: "yes" }), overlapWords(null)].map((s) => s.slice(0, 9))).toEqual(["Yes: the ", "The check"]);
});

it("links a notification to its match", () => {
  expect(notificationLink({ id: "n", kind: "ideamarket.signed", title: "", data: { match_id: "match_1" }, read: false } as never)).toBe("/idea-market/matches/match_1");
});

it("has no accessibility problems a machine can find", async () => {
  for (const ui of [<IdeaView key="a" id="idea_1" />, <IdeaView key="b" id="idea_3" />, <MatchView key="c" id="match_3" />, <IdeaForm key="d" onDone={() => {}} />]) {
    const { container, unmount } = render(ui);
    await waitFor(() => expect(within(container).queryAllByRole("button").length).toBeGreaterThan(0));
    await act(async () => { await new Promise((r) => setTimeout(r, 40)); });
    expect(await axeViolations(container)).toEqual([]);
    unmount();
  }
});
