import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { matching, requests } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import * as http from "@/lib/api/http";
import { Toaster, clearToasts } from "@/components/kit";
import { useDeferredCommit } from "@/components/useDeferredCommit";
import DiscoverPage from "../page";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/discover", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { clearToasts(); vi.restoreAllMocks(); vi.useRealTimers(); });

const page = () => render(<><Toaster /><DiscoverPage /></>);
/** Sofía Ramírez's card (the second suggestion in the fixtures). */
const sofia = async () => (await screen.findAllByRole("article")).find((a) => within(a).queryByRole("heading", { name: "Sofía Ramírez" }))!;

describe("useDeferredCommit", () => {
  it("runs when the toast closes, not when cancelled, once only, and at once on unmount", () => {
    const a = vi.fn(), b = vi.fn(), c = vi.fn();
    const { result, unmount } = renderHook(() => useDeferredCommit());
    const commitA = result.current.schedule("a", a);
    result.current.schedule("b", b);
    expect(result.current.cancel("b")).toBe(true);
    expect(a).not.toHaveBeenCalled();
    commitA();
    commitA();
    expect(a).toHaveBeenCalledOnce();
    expect(b).not.toHaveBeenCalled();
    expect(result.current.cancel("a")).toBe(false); // already sent: too late to undo
    result.current.schedule("c", c);
    unmount();
    expect(c).toHaveBeenCalledOnce();
  });

  it("a stale commit from an earlier toast does not send a newer action early", () => {
    const first = vi.fn(), second = vi.fn();
    const { result } = renderHook(() => useDeferredCommit());
    const old = result.current.schedule("x", first);
    result.current.schedule("x", second);
    old();
    expect(first).not.toHaveBeenCalled();
    expect(second).not.toHaveBeenCalled();
  });

  it("flushes waiting actions with keepalive when the page is hidden", () => {
    const keep = vi.spyOn(http, "withKeepalive");
    const run = vi.fn();
    const { result } = renderHook(() => useDeferredCommit());
    result.current.schedule("p", run);
    window.dispatchEvent(new Event("pagehide"));
    expect(run).toHaveBeenCalledOnce();
    expect(keep).toHaveBeenCalledOnce();
    window.dispatchEvent(new Event("pagehide"));
    expect(run).toHaveBeenCalledOnce();
  });
});

describe("Discover suggestions", () => {
  it("keeps the API's order, best match first, even when that person is this week's Collision", async () => {
    page();
    const cards = await screen.findAllByRole("article");
    const api = await matching.suggestions();
    expect(cards.map((c) => within(c).getByRole("heading", { level: 3 }).textContent)).toEqual(api.map((s) => s.display_name));
    // The weekly person is badged on their card; the weekly section is a one-line strip, not a second card for them.
    expect(within(cards[0]!).getByText("Collision of the week")).toBeInTheDocument();
    const weekly = await screen.findByRole("region", { name: /Collision of the week/i });
    expect(weekly).toHaveTextContent("Lin Haoran is marked in your suggestions.");
    expect(within(weekly).queryByRole("heading", { name: "Lin Haoran" })).toBeNull();
    // It comes after the first suggestion, never above it.
    expect(cards[0]!.compareDocumentPosition(weekly) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows the weekly person as a card after the first suggestion when they are not in the queue", async () => {
    vi.spyOn(matching, "suggestions").mockResolvedValue((await matching.suggestions()).filter((s) => s.user_id !== "u_lin"));
    page();
    const cards = await screen.findAllByRole("article");
    const weekly = await screen.findByRole("region", { name: "Lin Haoran" });
    expect(cards).toHaveLength(2);
    expect(cards[0]!.compareDocumentPosition(weekly) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(weekly.compareDocumentPosition(cards[1]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("jumps to Saved for later in one tap", async () => {
    const user = userEvent.setup();
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    page();
    await screen.findAllByRole("article");
    await user.click(screen.getByRole("button", { name: /^Saved for later/ }));
    expect(scroll).toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Saved for later" })).toHaveFocus();
  });

  it("skip is sent at once; Undo calls the server's undo and brings the card back", async () => {
    const skip = vi.spyOn(matching, "skip");
    const unskip = vi.spyOn(matching, "unskip");
    const user = userEvent.setup();
    page();
    await user.click(within(await sofia()).getByRole("button", { name: "Skip" }));
    expect(await screen.findByText("Skipped Sofía Ramírez.")).toBeInTheDocument();
    expect(skip).toHaveBeenCalledWith("u_sofia");
    expect(screen.getAllByRole("article")).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getAllByRole("article")).toHaveLength(3);
    await waitFor(() => expect(unskip).toHaveBeenCalledWith("u_sofia"));
  });

  it("skipping this week's Collision person never brings them back as the big weekly card", async () => {
    const user = userEvent.setup();
    page();
    const lin = (await screen.findAllByRole("article")).find((a) => within(a).queryByRole("heading", { name: "Lin Haoran" }))!;
    await user.click(within(lin).getByRole("button", { name: "Skip" }));
    expect(await screen.findByText("Skipped Lin Haoran.")).toBeInTheDocument();
    const weekly = await screen.findByRole("region", { name: /Collision of the week/i });
    expect(within(weekly).queryByRole("heading", { name: "Lin Haoran" })).toBeNull();
    expect(weekly).not.toHaveTextContent("Lin Haoran");
    expect((await matching.collision()).collision).toBeNull(); // the (mock) server agrees after a reload
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(screen.getByRole("region", { name: /Collision of the week/i }))
      .toHaveTextContent("Lin Haoran is marked in your suggestions."));
  });

  it("save shows the person under Saved for later at once; Undo unsaves", async () => {
    const save = vi.spyOn(matching, "save");
    const unsave = vi.spyOn(matching, "unsave");
    const user = userEvent.setup();
    page();
    await user.click(within(await sofia()).getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved Sofía Ramírez for later.")).toBeInTheDocument();
    expect(save).toHaveBeenCalledWith("u_sofia");
    const savedSec = screen.getByRole("region", { name: "Saved for later" });
    expect(within(savedSec).getByRole("link", { name: "Sofía Ramírez" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(unsave).toHaveBeenCalledWith("u_sofia"));
    expect(within(savedSec).queryByRole("link", { name: "Sofía Ramírez" })).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(3);
  });

  it("a refused skip puts the card back and says why", async () => {
    vi.spyOn(matching, "skip").mockRejectedValue(new ApiError(404, "This member is no longer here."));
    const user = userEvent.setup();
    page();
    await user.click(within(await sofia()).getByRole("button", { name: "Skip" }));
    expect(await screen.findByText("This member is no longer here.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(3));
  });

  it("never shows the match score", async () => {
    const { container } = page();
    await screen.findAllByRole("article");
    const sug = await matching.suggestions();
    for (const s of sug) expect(container.textContent).not.toContain(String(s.score));
  });

  it("connects from a sheet: sends the note, removes the card and confirms", async () => {
    const send = vi.spyOn(requests, "send");
    const user = userEvent.setup();
    page();
    await user.click(within(await sofia()).getByRole("button", { name: "Connect" }));
    const sheet = await screen.findByRole("dialog", { name: "Connect with Sofía Ramírez" });
    expect(within(sheet).getByLabelText("Short note")).toHaveAttribute("maxLength", "500");
    expect(sheet).toHaveTextContent(/AI agents cannot send connect requests/);
    await user.type(within(sheet).getByLabelText("Short note"), "Bayes for counts?");
    await user.click(within(sheet).getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Request sent to Sofía Ramírez.")).toBeInTheDocument();
    expect(send).toHaveBeenCalledWith("u_sofia", "Bayes for counts?");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(2);
  });

  it("a refused connect puts the card back and says why", async () => {
    vi.spyOn(requests, "send").mockRejectedValue(new ApiError(403, "This member blocked you."));
    const user = userEvent.setup();
    page();
    await user.click(within(await sofia()).getByRole("button", { name: "Connect" }));
    await user.click(await screen.findByRole("button", { name: "Send request" }));
    expect(await screen.findByText("This member blocked you.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(3));
  });

  it("stops weekly intros from the card's More sheet, with an undo", async () => {
    const optIn = vi.spyOn(matching, "collisionOptIn");
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: "More about weekly intros" }));
    await user.click(await screen.findByRole("button", { name: "Stop weekly intros" }));
    expect(optIn).toHaveBeenCalledWith(false);
    expect(await screen.findByText("Weekly intros stopped.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Opt in" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(optIn).toHaveBeenLastCalledWith(true));
  });

  it("an empty list says why, and what helps, in the words of the API", async () => {
    vi.spyOn(matching, "suggestions").mockResolvedValue([]);
    vi.spyOn(matching, "emptyState").mockResolvedValue({
      reason: "few_members", title: "Agora is still small", text: "Few people here yet.", new_fit: { enabled: false },
      facts: [{ kind: "field_few", text: "Fewer than five in your field." }],
      steps: [
        { kind: "complete_profile", label: "Complete your profile", hint: "Still missing: your topics.", path: "/profile/edit?section=research" },
        { kind: "something_new", label: "From a later version", hint: "", path: null },
        { kind: "check_again", label: "Check again", hint: "", path: null },
      ],
    });
    page();
    expect(await screen.findByText("Agora is still small")).toBeInTheDocument();
    expect(screen.getByText("Fewer than five in your field.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Complete your profile/ })).toHaveAttribute("href", "/profile/edit?section=research");
    expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
    expect(screen.queryByText("From a later version")).toBeNull();
    expect(screen.queryByText("You are all caught up")).toBeNull();
  });

  it("asks for the reason only after the last skip arrived, and brings skipped people back", async () => {
    const one = (await matching.suggestions()).slice(1, 2);
    const list = vi.spyOn(matching, "suggestions").mockResolvedValue(one);
    const why = vi.spyOn(matching, "emptyState");
    let arrived = () => {};
    vi.spyOn(matching, "skip").mockImplementation(() => new Promise((r) => { arrived = () => r({ ok: true }); }));
    const all = vi.spyOn(matching, "unskipAll").mockResolvedValue({ ok: true, restored: 1 });
    why.mockResolvedValue({ reason: "few_members", title: "Agora is still small", text: "", facts: [], new_fit: { enabled: false },
      steps: [{ kind: "undo_skips", label: "Bring back the people you skipped", hint: "", path: null, count: 1 }] });
    const user = userEvent.setup();
    page();
    await user.click(within(await sofia()).getByRole("button", { name: "Skip" }));
    await screen.findByText("Skipped Sofía Ramírez.");
    expect(why).not.toHaveBeenCalled();
    await act(async () => arrived());
    await user.click(await screen.findByRole("button", { name: /Bring back the people you skipped/ }));
    expect(all).toHaveBeenCalledOnce();
    expect(await sofia()).toBeTruthy();
    expect(list.mock.calls.length).toBeGreaterThan(1);
  });

  it("turns on the notice from the empty list when it is offered, and keeps the focus there", async () => {
    vi.spyOn(matching, "suggestions").mockResolvedValue([]);
    const base = { reason: "few_members" as const, title: "Agora is still small", text: "" };
    vi.spyOn(matching, "emptyState")
      .mockResolvedValueOnce({ ...base, facts: [], new_fit: { enabled: true, wanted: false },
        steps: [{ kind: "new_fit_notice", label: "Tell me when new people fit my work", hint: "", path: null }] })
      .mockResolvedValue({ ...base, facts: [{ kind: "notice_on", text: "We will tell you." }], new_fit: { enabled: true, wanted: true }, steps: [] });
    const set = vi.spyOn(matching, "setNewFit").mockResolvedValue({ enabled: true, wanted: true });
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: /Tell me when new people fit my work/ }));
    expect(set).toHaveBeenCalledWith(true);
    expect(await screen.findByText("We will tell you.")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Agora is still small" })).toHaveFocus();
  });

  it("says a refused step did not work and keeps it there", async () => {
    vi.spyOn(matching, "suggestions").mockResolvedValue([]);
    vi.spyOn(matching, "emptyState").mockResolvedValue({ reason: "all_seen", title: "All seen", text: "", facts: [], new_fit: { enabled: false },
      steps: [{ kind: "undo_skips", label: "Bring them back", hint: "", path: null, count: 1 }] });
    vi.spyOn(matching, "unskipAll").mockRejectedValue(new ApiError(500, "Agora had a problem."));
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: "Bring them back" }));
    expect(await screen.findByText("Agora had a problem.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Bring them back" })).toBeInTheDocument();
  });

  it("when the reason cannot be read, one true sentence and a retry", async () => {
    vi.spyOn(matching, "suggestions").mockResolvedValue([]);
    const why = vi.spyOn(matching, "emptyState").mockRejectedValue(new ApiError(500, "down"));
    const user = userEvent.setup();
    page();
    expect(await screen.findByText("Nobody to show right now")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Edit your profile" })).toHaveAttribute("href", "/profile/edit");
    await user.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(why).toHaveBeenCalledTimes(2));
  });

  it("shows an error with a retry", async () => {
    const spy = vi.spyOn(matching, "suggestions").mockRejectedValueOnce(new ApiError(500, "Matching is down."));
    const user = userEvent.setup();
    page();
    const alert = (await screen.findByText("Matching is down.")).closest<HTMLElement>("[role=alert]")!;
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    await act(async () => {});
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("shows no colleagues section when there are none (the default)", async () => {
    page();
    await screen.findAllByRole("article");
    await act(async () => {});
    expect(screen.queryByRole("heading", { name: "People you already publish with" })).toBeNull();
  });

  it("lists people the member already publishes with, apart from the suggestions", async () => {
    vi.spyOn(matching, "colleagues").mockResolvedValue([
      { user_id: "u_col", display_name: "Col Ito", headline: "Postdoc · Biology", fields: ["Biology"], score: 0.4, why: "", cross_field: false, shelf: "known_colleague" },
    ]);
    page();
    const section = (await screen.findByRole("heading", { name: "People you already publish with" })).closest("section")!;
    expect(within(section).getByRole("link", { name: "Col Ito" })).toHaveAttribute("href", "/profile/u_col");
    expect(within(section).getByText("Postdoc · Biology")).toBeInTheDocument();
    expect(within(section).queryByText(/0\.4/)).toBeNull(); // no score
  });

  it("stays quiet when the colleagues list cannot be loaded", async () => {
    vi.spyOn(matching, "colleagues").mockRejectedValue(new ApiError(500, "Colleagues are down."));
    page();
    await screen.findAllByRole("article");
    await act(async () => {});
    expect(screen.queryByText("Colleagues are down.")).toBeNull();
    expect(screen.queryByRole("heading", { name: "People you already publish with" })).toBeNull();
  });

  it("shows the evidence lines of a card only when the server sends them", async () => {
    const base = { headline: "", fields: ["Biology"], score: 0.4, cross_field: false };
    vi.spyOn(matching, "suggestions").mockResolvedValue([
      { ...base, user_id: "u_a", display_name: "Ana Ito", why: "Similar research profile",
        evidence: [{ kind: "coauthors", text: "You share 2 co-authors" }, { kind: "offers", text: "They work with flow cytometry, which you asked about" }] },
      { ...base, user_id: "u_b", display_name: "Bo Lind", why: "Similar research profile" },
    ]);
    page();
    const cards = await screen.findAllByRole("article");
    const lists = screen.getAllByRole("list", { name: "What this is based on" });
    expect(lists).toHaveLength(1);
    expect(within(lists[0]!).getAllByRole("listitem").map((li) => li.textContent)).toEqual(
      ["You share 2 co-authors", "They work with flow cytometry, which you asked about"]);
    expect(cards.length).toBeGreaterThan(0);
  });

  it("shows no matching questions when they are switched off (the default) or cannot be loaded", async () => {
    page();
    await screen.findAllByRole("article");
    await act(async () => {});
    expect(screen.queryByRole("heading", { name: "Help us find the right people" })).toBeNull();
  });

  it("stays quiet when the matching questions cannot be loaded", async () => {
    vi.spyOn(matching, "answers").mockRejectedValue(new ApiError(500, "Answers are down."));
    page();
    await screen.findAllByRole("article");
    await act(async () => {});
    expect(screen.queryByText("Answers are down.")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Help us find the right people" })).toBeNull();
  });

  it("saves every answer with the member's choice of who each is for, and says why a save failed", async () => {
    vi.spyOn(matching, "answers").mockResolvedValue(
      { enabled: true, offers: ["flow cytometry"], wants: [], levels: { offers: "matching", wants: "matching" }, limits: { items: 8, length: 80 } });
    const save = vi.spyOn(matching, "saveAnswers").mockRejectedValueOnce(new ApiError(400, "this text is not allowed"))
      .mockResolvedValue({ enabled: true });
    const user = userEvent.setup();
    page();
    const offers = await screen.findByLabelText("What could you help someone with?");
    await waitFor(() => expect(offers).toHaveValue("flow cytometry"));
    expect(screen.queryByText("How much does each one matter?")).toBeNull(); // no wishes yet
    for (const box of screen.getAllByRole("combobox", { name: /Who is this for/ })) {
      expect(box).toHaveTextContent("Matching only, never shown"); // nobody sees an answer unless the member says so
    }
    await user.type(screen.getByLabelText("What are you looking for?"), "beam time{enter} cryostat {enter}Beam  time");
    await user.click(within(screen.getByRole("radiogroup", { name: "How much does this matter: cryostat" })).getByRole("radio", { name: "A lot" }));
    const far = screen.getByRole("slider", { name: "How far from your own field should we look?" });
    expect(far).toHaveAttribute("aria-valuetext", "No preference");
    fireEvent.change(far, { target: { value: "5" } });
    expect(far).toHaveAttribute("aria-valuetext", "As far from my field as possible");
    await user.click(screen.getByRole("combobox", { name: /Who is this for\?\s*\(What are you looking for/ }));
    await user.click(await screen.findByRole("option", { name: "Also shown on my match cards" }));
    await user.click(screen.getByRole("button", { name: "Save answers" }));
    expect(await screen.findByText("this text is not allowed")).toHaveAttribute("role", "alert");
    await user.click(screen.getByRole("button", { name: "Save answers" }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
    expect(save).toHaveBeenLastCalledWith({
      offers: ["flow cytometry"], wants: ["beam time", "cryostat"], importance: { "beam time": "normal", cryostat: "high" }, distance: 5,
      levels: { offers: "matching", wants: "shown", importance: "matching", distance: "matching" },
    });
    await screen.findByText("Saved. Your suggestions will take it into account.");
  });

  it("shows one error box, not one per section, when matching is down", async () => {
    vi.spyOn(matching, "suggestions").mockRejectedValueOnce(new ApiError(500, "Matching is down."));
    vi.spyOn(matching, "collision").mockRejectedValueOnce(new ApiError(500, "Matching is down."));
    page();
    await screen.findByText("Matching is down.");
    await act(async () => {});
    expect(screen.getAllByText("Matching is down.")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: /Collision of the week/i })).not.toBeInTheDocument();
  });
});
