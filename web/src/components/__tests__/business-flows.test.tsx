import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockInvite } from "@/lib/api/mock/business";
import { business } from "@/lib/api/business";
import BusinessPage from "@/app/(app)/business/page";
import { OrgDetail } from "../business/OrgDetail";
import { OrgTeam } from "../business/OrgTeam";
import { JoinInvite } from "../business/JoinInvite";
import { IntroFromProfile } from "../business/IntroFromProfile";
import { chooseOption } from "@/test/select";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/business", useSearchParams: () => new URLSearchParams(), useParams: () => ({}) }));
beforeEach(() => { setMockMode(true); resetMock(); push.mockReset(); window.location.hash = ""; });

describe("Member side", () => {
  it("accepts an intro only after being told the chat shows their name, then can mute the organisation", async () => {
    const user = userEvent.setup();
    render(<BusinessPage />);
    await user.click(await screen.findByRole("tab", { name: /My contacts/ }));
    const intro = await screen.findByRole("article", { name: "Intro from Northwind Bio" });
    await user.click(within(intro).getByRole("button", { name: "Accept" }));
    expect(within(intro).getByText(/see your name as it appears in chat/)).toBeInTheDocument();
    await user.click(within(intro).getByRole("button", { name: "Accept and open a chat" }));
    expect(await screen.findByRole("link", { name: "Open the chat" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Mute Northwind Bio" }));
    const muted = await screen.findByRole("list", { name: "Muted organisations" });
    await user.click(within(muted).getByRole("button", { name: "Unmute" }));
    await vi.waitFor(() => expect(screen.queryByRole("list", { name: "Muted organisations" })).toBeNull());
  });

  it("withdraws a raised hand", async () => {
    await business.raiseHand("br_2", "me");
    const user = userEvent.setup();
    render(<BusinessPage />);
    await user.click(await screen.findByRole("tab", { name: /My contacts/ }));
    const list = await screen.findByRole("list", { name: "Your raised hands" });
    await user.click(within(list).getByRole("button", { name: "Withdraw" }));
    await user.click(within(list).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText(/You have not raised your hand/)).toBeInTheDocument();
  });
});

describe("Organisation tools", () => {
  it("edits, closes and reopens briefs", async () => {
    const user = userEvent.setup();
    render(<OrgDetail slug="mycelia-labs" />);
    const list = await screen.findByRole("list", { name: "Your briefs" });
    await user.click(within(list).getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit Try our soil sensor kit for 3 weeks" });
    const title = within(form).getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Try the new kit");
    await user.click(within(form).getByRole("button", { name: "Save changes" }));
    await screen.findByText("Try the new kit", { selector: "li strong" });
    const again = await screen.findByRole("list", { name: "Your briefs" });
    await user.click(within(again).getByRole("button", { name: "Close" }));
    await user.click(within(again).getByRole("button", { name: "Close brief" }));
    expect(await screen.findByRole("button", { name: "Reopen" })).toBeInTheDocument();
  });

  it("answers a hand, follows up with an intro without any id, and lists it", async () => {
    const send = vi.spyOn(business, "sendIntro");
    const user = userEvent.setup();
    render(<OrgDetail slug="mycelia-labs" />);
    const hand = await screen.findByRole("article", { name: "Raised hand from quiet-heron" });
    await user.click(within(hand).getByRole("button", { name: "Accept" }));
    await user.click(within(hand).getByRole("button", { name: "Accept and open a chat" }));
    await user.click(await screen.findByRole("button", { name: "Send an intro request" }));
    const form = screen.getByRole("form", { name: "Intro request to quiet-heron" });
    await user.type(within(form).getByLabelText(/Message/), "We would love to follow up on your bog tests.");
    await user.click(within(form).getByRole("button", { name: "Send intro request" }));
    expect(send).toHaveBeenCalledWith("mycelia-labs", expect.objectContaining({ hand_id: "h_1" }));
    expect(await screen.findByRole("list", { name: "Intro requests sent" })).toHaveTextContent("to quiet-heron");
  });

  it("makes an invite link, changes a role and removes a teammate", async () => {
    const user = userEvent.setup();
    render(<OrgDetail slug="mycelia-labs" />);
    const team = await screen.findByRole("list", { name: "Team" });
    await user.click(screen.getByRole("button", { name: "Create invite link" }));
    expect((await screen.findByLabelText(/works once/) as HTMLInputElement).value).toMatch(/\/business\/join#mock-invite-/);
    await user.click(within(team).getByRole("button", { name: "Make admin" }));
    expect(await screen.findByRole("button", { name: "Make member" })).toBeInTheDocument();
    const row = within(await screen.findByRole("list", { name: "Team" })).getByText("Lin H.").closest("li")!;
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    await vi.waitFor(() => expect(screen.queryByText("Lin H.")).toBeNull());
  });

  it("does not read the team again after somebody left it, and names the page when there is none", async () => {
    const seat = { seat_id: "s1", role: "member" as const, accepted: true, you: true, name: "Ada", link: false };
    const read = vi.spyOn(business, "seats").mockResolvedValue([seat as never]);
    vi.spyOn(business, "removeSeat").mockResolvedValue(undefined as never);
    const user = userEvent.setup();
    const { unmount } = render(<OrgTeam slug="mycelia-labs" role="member" />);
    await user.click(await screen.findByRole("button", { name: "Leave" }));
    await user.click(screen.getByRole("button", { name: "Leave" }));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/business"));
    expect(read).toHaveBeenCalledTimes(1);
    unmount();
    vi.restoreAllMocks();
    vi.spyOn(business, "org").mockRejectedValue(new Error("organisation not found"));
    render(<OrgDetail slug="gone" />);
    expect(await screen.findByRole("heading", { level: 1, name: "Organisation" })).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it("asks for a yearly plan showing the exact amount, then cancels the request", async () => {
    const user = userEvent.setup();
    render(<OrgDetail slug="mycelia-labs" />);
    await user.click(await screen.findByRole("radio", { name: /Yearly/ }));
    await user.click(screen.getByRole("button", { name: "Request Business" }));
    expect(screen.getByText(/3,490 CAD a year/, { selector: ".small" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send request" }));
    await user.click(await screen.findByRole("button", { name: "Cancel request" }));
    await user.click(screen.getByRole("button", { name: "Cancel it" }));
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Cancel request" })).toBeNull());
  });

  it("edits the page and closes the organisation after a confirmation", async () => {
    const user = userEvent.setup();
    render(<OrgDetail slug="mycelia-labs" />);
    await user.click(await screen.findByText("Edit the page"));
    const form = screen.getByRole("form", { name: "Edit organisation page" });
    const web = within(form).getByLabelText(/Website/);
    await user.clear(web);
    await user.type(web, "javascript:alert(1)");
    await user.click(within(form).getByRole("button", { name: "Save page" }));
    expect(await screen.findByText(/Enter a website address/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close this organisation" }));
    await user.click(screen.getByRole("button", { name: "Close for good" }));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/business"));
  });
});

describe("Invites and profile intros", () => {
  it("joins a team from a link and rejects a dead one", async () => {
    mockInvite("good-code-1234567890", "northwind-bio");
    window.location.hash = "#good-code-1234567890";
    const user = userEvent.setup();
    const view = render(<JoinInvite />);
    expect(await screen.findByText("Northwind Bio")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Join the team" }));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/business/northwind-bio"));
    view.unmount();
    window.location.hash = "#nope-nope-nope";
    render(<JoinInvite />);
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid any more");
  });

  it("offers an intro from a profile to paid seat holders, with one refusal for everyone who did not opt in", async () => {
    const user = userEvent.setup();
    render(<IntroFromProfile userId="u_private" />);
    await user.click(await screen.findByRole("button", { name: "Send an intro request as Mycelia Labs" }));
    await chooseOption(screen.getByLabelText("About"), "pilot", user);
    await user.type(screen.getByLabelText(/Message/), "Would you pilot our soil sensor this spring?");
    await user.click(screen.getByRole("button", { name: "Send intro request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This member is not taking intro requests for that");
  });
});
