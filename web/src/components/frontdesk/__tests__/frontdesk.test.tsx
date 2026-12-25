import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import FrontDeskPage from "@/app/(app)/front-desk/page";
import { AskDesk } from "@/app/desk/[slug]/AskDesk";
import { frontdesk, type AskResult } from "@/lib/api/frontdesk";
import { ApiError, setMockMode } from "@/lib/api/http";
import { setMockFrontdesk } from "@/lib/api/mock/frontdesk";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";

const nav = vi.hoisted(() => ({ query: "", push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => nav, usePathname: () => "/front-desk", useSearchParams: () => new URLSearchParams(nav.query), useParams: () => ({}) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); nav.query = ""; nav.push.mockClear(); localStorage.clear(); });

const at = (query: string) => { nav.query = query; return render(<FrontDeskPage />); };
const card = (name: RegExp) => screen.findByRole("article", { name });

describe("Front Desk, the author's side", () => {
  it("lists desks and lets me accept an invitation to help", async () => {
    const { container } = at("");
    expect(await screen.findByText("3 questions wait for you")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(within(await card(/^Invitation to help/)).getByRole("button", { name: "Accept" }));
    expect(await screen.findByText("You help")).toBeInTheDocument();
  });

  it("opens a new desk and goes to it", async () => {
    at("");
    await userEvent.type(await screen.findByLabelText("Your paper"), "10.9/new");
    await userEvent.click(screen.getByRole("button", { name: "Open the desk" }));
    await vi.waitFor(() => expect(nav.push).toHaveBeenCalledWith(expect.stringMatching(/^\/front-desk\?desk=desk_new/)));
  });

  it("sends an AI draft only when I approve it", async () => {
    const { container } = at("desk=desk_1");
    const q = await card(/Which form of 15N/);
    expect(q).toHaveTextContent("Nothing is sent until you approve it.");
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(within(q).getByRole("button", { name: "Send as it is" }));
    await vi.waitFor(() => expect(q).toHaveTextContent("Written by AI, approved by you or a helper"));
    expect(q).toHaveTextContent("Only the reader sees this");
  });

  it("warns when a draft uses a private note, and lets me edit it", async () => {
    at("desk=desk_1");
    const q = await card(/Did shading change/);
    await userEvent.click(within(q).getByRole("button", { name: "Draft with AI" }));
    expect(await within(q).findByText(/repeats words from a private note/)).toBeInTheDocument();
    await userEvent.click(within(q).getByRole("button", { name: "Edit first" }));
    const box = within(q).getByLabelText("Your answer");
    await userEvent.clear(box);
    await userEvent.type(box, "Only the flow.");
    const send = vi.spyOn(frontdesk, "answer");
    await userEvent.click(within(q).getByLabelText("Keep as a note for next time"));
    expect(within(q).getByRole("radio", { name: /^Private/ })).toBeChecked();
    await userEvent.click(within(q).getByRole("button", { name: "Send answer" }));
    expect(send).toHaveBeenCalledWith("desk_1", "q_b", { text: "Only the flow.", publish: false, save_as_note: true, quotable: false, replace: false, from_draft: true });
    await vi.waitFor(() => expect(q).toHaveTextContent("Written with AI help, approved by you or a helper"));
  });

  it("offers no AI draft for a reader who was told that no AI answers here", async () => {
    at("desk=desk_1");
    const q = await card(/Can I reuse/);
    expect(q).toHaveTextContent("told that no AI answers here");
    expect(within(q).queryByRole("button", { name: "Draft with AI" })).toBeNull();
  });

  it("lets me write my own words instead of the draft", async () => {
    at("desk=desk_1");
    const q = await card(/Which form of 15N/);
    await userEvent.click(within(q).getByRole("button", { name: "Write my own" }));
    await userEvent.type(within(q).getByLabelText("Your answer"), "See the methods.");
    await userEvent.click(within(q).getByLabelText("Show question and answer on the public page"));
    const send = vi.spyOn(frontdesk, "answer");
    await userEvent.click(within(q).getByRole("button", { name: "Send answer" }));
    expect(send).toHaveBeenCalledWith("desk_1", "q_a", expect.objectContaining({ from_draft: false, publish: true }));
    await vi.waitFor(() => expect(q).toHaveTextContent("Answered by you or a helper"));
  });

  it("an alert's question comes first", async () => {
    at("desk=desk_1&q=q_d");
    expect(within(await screen.findByRole("region", { name: "The question you opened" })).getByRole("article")).toHaveTextContent("On the public page");
  });

  it("keeps notes readers may see apart from private ones, private first choice", async () => {
    const { container } = at("desk=desk_1&view=notes");
    expect(await card(/Plot 7/)).toHaveTextContent("Private: only this desk's people");
    expect(await card(/15N labelling/)).toHaveTextContent("Readers may see this");
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Write a note" }));
    const form = await screen.findByRole("form", { name: "New note" });
    expect(within(form).getByRole("radio", { name: /^Private/ })).toBeChecked();
    await userEvent.type(within(form).getByLabelText("Title"), "Dose");
    await userEvent.type(within(form).getByLabelText("Note"), "5 mg");
    await userEvent.click(within(form).getByRole("button", { name: "Save as private" }));
    expect(await card(/^Dose$/)).toHaveTextContent("Private");
  });

  it("says what changes when a private note is opened up", async () => {
    at("desk=desk_1&view=notes");
    await userEvent.click(within(await card(/Plot 7/)).getByRole("button", { name: "Edit" }));
    const form = await screen.findByRole("form", { name: "Edit note" });
    await userEvent.click(within(form).getByRole("radio", { name: /^Readers may see it/ }));
    expect(within(form).getByRole("status")).toHaveTextContent("After you save, readers may see its words.");
    expect(within(form).getByRole("button", { name: "Save: readers may see it" })).toBeInTheDocument();
  });

  it("works without AI: no draft button, and settings say so", async () => {
    setMockFrontdesk({ aiReady: false });
    const first = at("desk=desk_1");
    await card(/Can I reuse/);
    expect(screen.queryByRole("button", { name: "Draft with AI" })).toBeNull();
    first.unmount();
    at("desk=desk_1&view=settings");
    expect(await screen.findByText(/nothing is sent to an AI/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Try a question")).toBeNull();
  });

  it("changes settings", async () => {
    const { container } = at("desk=desk_1&view=settings");
    await userEvent.click(await screen.findByRole("switch", { name: "I am away" }));
    expect(await screen.findByLabelText("Message for readers")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Let an AI answer first" }));
    await vi.waitFor(() => expect(screen.queryByLabelText("I approve the first")).toBeNull());
    expect(await axeViolations(container)).toEqual([]);
  });

  it("explains a desk that is not open, and one that is not mine", async () => {
    const first = at("desk=desk_2");
    expect(await screen.findByText("The page is not public yet.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "See the public page" })).toBeNull();
    first.unmount();
    at("desk=nope");
    expect(await screen.findByText("This desk is not here")).toBeInTheDocument();
  });

  it("takes back a question I asked", async () => {
    at("tab=asked");
    const q = await card(/processing code/);
    await userEvent.click(within(q).getByRole("button", { name: "Take back" }));
    await userEvent.click(within(q).getByRole("button", { name: "Delete" }));
    await vi.waitFor(() => expect(screen.queryByText("Is the processing code public?")).toBeNull());
  });
});

describe("the public page", () => {
  const base: AskResult = { question_id: "q1", status: "escalated", answered: false, answer: "", answered_by: null, label: "", message: "Your question is with the author.", asker_token: "tok" };

  it("keeps a visitor's question and token until the answer comes, also after closing the page", async () => {
    vi.spyOn(frontdesk, "ask").mockResolvedValue(base);
    const poll = vi.spyOn(frontdesk, "poll").mockResolvedValue({ ...base, asker_token: undefined, status: "resolved", answered: true, answer: "Yes, 15N.", answered_by: "author", label: "Answered by the author", message: "" });
    const first = render(<AskDesk slug="s1" />);
    await userEvent.type(screen.getByLabelText("Your question"), "Labelled?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("Your question is with the author.")).toBeInTheDocument();
    first.unmount();
    const { container } = render(<AskDesk slug="s1" />);
    expect(await screen.findByText("Yes, 15N.")).toBeInTheDocument();
    expect(poll).toHaveBeenCalledWith("s1", "q1", "tok");
    expect(screen.queryByRole("button", { name: "Check for an answer" })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("tells the server when the page promised that no AI answers", async () => {
    const ask = vi.spyOn(frontdesk, "ask").mockResolvedValue(base);
    const { rerender } = render(<AskDesk slug="s3" />);
    for (const ai of [false, true]) {
      rerender(<AskDesk slug="s3" ai={ai} />);
      await userEvent.type(screen.getByLabelText("Your question"), "Why?");
      await userEvent.click(screen.getByRole("button", { name: "Ask" }));
      expect(ask).toHaveBeenLastCalledWith("s3", "Why?", !ai);
    }
  });

  it("always shows words for a waiting question, and a failed send keeps the text", async () => {
    vi.spyOn(frontdesk, "ask").mockRejectedValueOnce(new ApiError(429, "too many questions; please try again later")).mockResolvedValue({ ...base, message: "" });
    render(<AskDesk slug="s2" />);
    await userEvent.type(screen.getByLabelText("Your question"), "Why?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Too many questions; please try again later.");
    expect(screen.getByLabelText("Your question")).toHaveValue("Why?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("Your question is with the author.")).toBeInTheDocument();
  });

  it("says who answers, and when only members may ask", () => {
    const { rerender } = render(<AskDesk slug="s3" />);
    expect(screen.getByText(/No AI answers here/)).toBeInTheDocument();
    rerender(<AskDesk slug="s3" ai />);
    expect(screen.getByText(/An AI answers first/)).toBeInTheDocument();
    rerender(<AskDesk slug="s3" allowVisitors={false} />);
    expect(screen.getByRole("link", { name: "Sign in to ask" })).toHaveAttribute("href", "/signin");
    expect(screen.queryByLabelText("Your question")).toBeNull();
  });
});
