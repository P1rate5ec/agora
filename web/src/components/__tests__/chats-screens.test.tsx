// Chats, groups and notifications screens (wave 2 redesign): inbox search and tabs, privacy note folding, optimistic
// joins and reads with rollback, leaving a group, the stepped new-group sheet, invite-link parsing (C3) and no engine
// names anywhere a member can see or hear.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";
import { groups, notifications } from "@/lib/api";
import { parseGroupRef } from "@/lib/groupLink";
import { clearToasts, Toaster } from "@/components/kit";
import { ChatList } from "../ChatList";
import { resetChatPrivacyNote, ChatPrivacyNote, CHAT_PRIVACY_TEXT } from "../ChatPrivacyNote";
import { GroupDirectory } from "../groups/GroupDirectory";
import { shortTime } from "../ChatPreviewCard";
import { config } from "@/lib/config";
import ManagePage from "@/app/(app)/chats/[groupId]/manage/page";
import ChatsPage from "@/app/(app)/chats/page";
import GroupPage from "@/app/(app)/chats/[groupId]/page";
import ExplorePage from "@/app/(app)/groups/explore/page";
import JoinPage from "@/app/(app)/join/[groupId]/page";
import NotificationsPage from "@/app/(app)/notifications/page";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
const push = vi.fn();
let params: Record<string, string> = { groupId: "g_bayes" };
vi.mock("next/navigation", () => ({
  useParams: () => params, useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/chats", useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => { setMockMode(true); resetMock(); resetChatPrivacyNote(); push.mockReset(); params = { groupId: "g_bayes" }; });
afterEach(() => { setMockMode(null); clearToasts(); vi.restoreAllMocks(); });

const ENGINE = /zulip|mastodon|keycloak|jitsi/i;
function assertNoEngineNames() {
  expect(document.body.textContent ?? "").not.toMatch(ENGINE);
  for (const el of Array.from(document.querySelectorAll("[aria-label],[title],[alt],[placeholder]"))) {
    for (const a of ["aria-label", "title", "alt", "placeholder"]) expect(el.getAttribute(a) ?? "").not.toMatch(ENGINE);
  }
}

describe("no engine names on these screens", () => {
  it.each([
    ["chats", () => <ChatsPage />, "Lin Haoran"],
    ["group page", () => <GroupPage />, "Members"],
    ["explore", () => <ExplorePage />, "Reef Ecology Journal Club"],
    ["notifications", () => <NotificationsPage />, "Lin mentioned you"],
  ] as const)("%s", async (_n, ui, text) => {
    render(ui());
    await screen.findAllByText(text);
    assertNoEngineNames();
  });
  it("join page", async () => {
    params = { groupId: "g_open_climate" };
    render(<JoinPage />);
    await screen.findByRole("article", { name: "Open Climate Data Circle" });
    assertNoEngineNames();
  });
});

describe("chat inbox", () => {
  it("filters by the search text and splits Direct and Groups", async () => {
    const user = userEvent.setup();
    render(<ChatList />);
    await screen.findByRole("article", { name: /Lin Haoran/ });
    await user.type(screen.getByLabelText("Search conversations"), "chapter 5");
    expect(screen.queryByRole("article", { name: /Lin Haoran/ })).toBeNull();
    expect(screen.getByRole("article", { name: /Bayesian/ })).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Search conversations"));
    await user.click(screen.getByRole("tab", { name: /Direct/ }));
    expect(screen.getByRole("article", { name: /Lin Haoran/ })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: /Bayesian/ })).toBeNull();
  });
  it("the Groups tab lists every group: a row opens its chat, the avatar opens the group page (M8)", async () => {
    const user = userEvent.setup();
    render(<ChatsPage />);
    await user.click(await screen.findByRole("tab", { name: /Groups/ }));
    const list = await screen.findByRole("list", { name: "Your groups" });
    const bayes = within(list).getByRole("link", { name: /Open chat: Bayesian Methods Reading Group/ });
    expect(bayes).toHaveAttribute("href", `${config.chatUrl}/#narrow/channel/31-bayesian-methods-ab12cd34`);
    expect(bayes).toHaveAttribute("target", "_blank");
    expect(within(list).getByRole("link", { name: "Group details: Bayesian Methods Reading Group" })).toHaveAttribute("href", "/chats/g_bayes");
    // No chat for this group yet: the row falls back to the group's details.
    expect(within(list).getByRole("link", { name: "Open group: Plankton Modelling" })).toHaveAttribute("href", "/chats/g_plankton");
    expect(within(list).getByText(/who wants to lead Thursday/)).toBeInTheDocument();
  });
  it("muted chats look quiet, have their own tab and never count as unread", async () => {
    const user = userEvent.setup();
    render(<ChatList />);
    const kwame = await screen.findByRole("article", { name: /Kwame Mensah/ });
    expect(kwame).toHaveClass("is-muted");
    expect(within(kwame).getByText("Muted")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Muted/ }));
    expect(screen.getByRole("article", { name: /Kwame Mensah/ })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: /Lin Haoran/ })).toBeNull();
  });
  it("puts New group, Find a group, joining by link and refresh in the overflow sheet (M6, M7)", async () => {
    const user = userEvent.setup();
    render(<ChatsPage />);
    await user.click(await screen.findByRole("button", { name: "More chat actions" }));
    const sheet = screen.getByRole("dialog", { name: "Chats" });
    expect(within(sheet).getByRole("link", { name: "Find a group" })).toHaveAttribute("href", "/groups/explore");
    expect(within(sheet).getByRole("button", { name: "Refresh" })).toBeInTheDocument();
    await user.click(within(sheet).getByRole("button", { name: "Join with an invite link" }));
    expect(screen.getByRole("dialog", { name: "Join with an invite link" })).toBeInTheDocument();
    expect(screen.getByLabelText("Invite link or group name")).toBeInTheDocument();
  });
  it("short times read like an inbox", () => {
    const now = Date.parse("2026-12-12T12:00:00Z");
    expect(shortTime("2026-12-12T11:59:30Z", now)).toBe("now");
    expect(shortTime("2026-12-12T11:48:00Z", now)).toBe("12m");
    expect(shortTime("2026-12-12T09:00:00Z", now)).toBe("3h");
  });
});

describe("chat privacy note", () => {
  it("folds into a chip for this visit but never disappears", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<ChatPrivacyNote />);
    expect(screen.getByTestId("chat-privacy")).toHaveTextContent(CHAT_PRIVACY_TEXT);
    await user.click(screen.getByRole("button", { name: "Fold the privacy note" }));
    const chip = screen.getByTestId("chat-privacy");
    expect(chip).toHaveTextContent("Not end-to-end encrypted");
    expect(chip).toHaveTextContent(CHAT_PRIVACY_TEXT); // still read out in full
    unmount();
    render(<ChatPrivacyNote />);
    await user.click(screen.getByRole("button", { name: /Not end-to-end encrypted/ }));
    expect(screen.getByRole("note")).toHaveTextContent(CHAT_PRIVACY_TEXT);
  });
});

describe("new group sheet", () => {
  it("walks name, people, then creates with the picked connection and opens the group", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(groups, "create");
    render(<><ChatsPage /><Toaster /></>);
    await user.click((await screen.findAllByRole("button", { name: "New group" }))[0]!); // desktop header copy and narrow-screen copy under the tabs
    const sheet = screen.getByRole("dialog", { name: "New group" });
    expect(within(sheet).getByRole("button", { name: "Next" })).toBeDisabled();
    await user.type(within(sheet).getByLabelText("Group name"), "Soil lab");
    await user.click(within(sheet).getByRole("button", { name: "Next" }));
    await user.click(await within(sheet).findByRole("checkbox", { name: /Lin Haoran/ }));
    await user.click(within(sheet).getByRole("button", { name: "Create group" }));
    await vi.waitFor(() => expect(create).toHaveBeenCalledWith(expect.objectContaining({ name: "Soil lab", member_ids: ["u_lin"], ai_policy: "humans_only" })));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/chats\/g_/)));
    expect(await screen.findByText(/Soil lab created/)).toBeInTheDocument();
  });
});

describe("group page", () => {
  it("has one primary Open chat button that opens the group's chat in a new tab, and the rest in an overflow (B4)", async () => {
    const user = userEvent.setup();
    render(<GroupPage />);
    const open = await screen.findByRole("link", { name: /Open chat/ });
    expect(open).toHaveAttribute("href", `${config.chatUrl}/#narrow/channel/31`);
    expect(open).toHaveAttribute("target", "_blank");
    // Nothing administrative inline.
    expect(screen.queryByRole("button", { name: "Create link" })).toBeNull();
    expect(screen.queryByRole("radio", { name: /Public/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "More for this group" }));
    const sheet = screen.getByRole("dialog", { name: "Bayesian Methods Reading Group" });
    expect(within(sheet).getByRole("link", { name: "Manage group" })).toHaveAttribute("href", "/chats/g_bayes/manage");
    expect(within(sheet).getByRole("link", { name: "Invite people" })).toHaveAttribute("href", "/chats/g_bayes/manage?open=links");
  });
  it("a group without a chat yet says so instead of a dead link", async () => {
    mockDb().groups[0]!.chat_channel_id = null;
    render(<GroupPage />);
    expect(await screen.findByRole("button", { name: "Open chat" })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(/chat is not ready yet/);
  });
  it("members: five shown, everyone in a sheet; an admin removes someone only after confirming", async () => {
    const user = userEvent.setup();
    const remove = vi.spyOn(groups, "removeMember");
    render(<><GroupPage /><Toaster /></>);
    await user.click(await screen.findByRole("button", { name: /Manage 4 members/ }));
    const sheet = screen.getByRole("dialog", { name: "Members (4)" });
    expect(within(sheet).getByRole("button", { name: "Actions for Ada Okafor" })).toBeInTheDocument(); // admins: "Remove as admin" only
    await user.click(within(sheet).getByRole("button", { name: "Actions for Lin Haoran" }));
    await user.click(screen.getByRole("button", { name: "Remove from group" }));
    expect(remove).not.toHaveBeenCalled();
    const confirm = screen.getByRole("dialog", { name: "Remove Lin Haoran?" });
    await user.click(within(confirm).getByRole("button", { name: "Remove" }));
    expect(remove).toHaveBeenCalledWith("g_bayes", "u_lin");
    expect(await screen.findByText(/Lin Haoran was removed/)).toBeInTheDocument();
  });
  it("Manage group is admins only and opens each tool in its own sheet", async () => {
    const user = userEvent.setup();
    render(<ManagePage />);
    await user.click(await screen.findByRole("button", { name: /Invite links/ }));
    expect(within(screen.getByRole("dialog", { name: "Invite links" })).getByRole("button", { name: "Create link" })).toBeInTheDocument();
    params = { groupId: "g_plankton" };
    render(<ManagePage />);
    expect(await screen.findByText("Only group admins can manage this group")).toBeInTheDocument();
  });
  it("leaving asks first, then leaves and goes back to Chats", async () => {
    const user = userEvent.setup();
    const leave = vi.spyOn(groups, "leave");
    render(<><GroupPage /><Toaster /></>);
    await user.click(await screen.findByRole("button", { name: "More for this group" }));
    await user.click(screen.getByRole("button", { name: "Leave group" }));
    expect(leave).not.toHaveBeenCalled();
    const sheet = screen.getByRole("dialog", { name: /Leave Bayesian/ });
    await user.click(within(sheet).getByRole("button", { name: "Leave group" }));
    expect(leave).toHaveBeenCalledWith("g_bayes");
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/chats"));
    expect(mockDb().groups.some((g) => g.id === "g_bayes")).toBe(false);
  });
  it("a public group's link can be copied, with a toast", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText");
    mockDb().groups[0]!.visibility = "public";
    render(<><GroupPage /><Toaster /></>);
    await user.click(await screen.findByRole("button", { name: "More for this group" }));
    await user.click(screen.getByRole("button", { name: /Copy group link/ }));
    expect(writeText).toHaveBeenCalledWith(expect.stringMatching(/\/join\/g_bayes$/));
    expect(await screen.findByText("Group link copied")).toBeInTheDocument();
  });
});

describe("group directory", () => {
  it("asking to join shows pending at once and rolls back when it fails", async () => {
    const user = userEvent.setup();
    let fail: (e: Error) => void = () => {};
    vi.spyOn(groups, "requestJoin").mockImplementation(() => new Promise((_r, rej) => { fail = rej; }));
    render(<GroupDirectory />);
    const reef = await screen.findByRole("article", { name: "Reef Ecology Journal Club" });
    await user.click(within(reef).getByRole("button", { name: /Ask to join/ }));
    expect(within(reef).getByText("Request pending")).toBeInTheDocument();
    fail(new Error("group is full"));
    expect(await screen.findByRole("alert")).toHaveTextContent("group is full");
    expect(within(screen.getByRole("article", { name: "Reef Ecology Journal Club" })).getByRole("button", { name: /Ask to join/ })).toBeInTheDocument();
  });
});

describe("notifications", () => {
  it("groups by day, filters by kind and marks a row read at once", async () => {
    const user = userEvent.setup();
    render(<NotificationsPage />);
    expect(await screen.findByRole("heading", { name: "Earlier" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Mentions/ }));
    expect(screen.getByText("Lin mentioned you")).toBeInTheDocument();
    expect(screen.queryByText("New connect request")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Mark read: Lin mentioned you" }));
    expect(screen.queryByRole("button", { name: "Mark read: Lin mentioned you" })).toBeNull();
    expect(mockDb().notifications.find((n) => n.id === "n2")?.read).toBe(true);
  });
  it("rolls a failed read back and says why", async () => {
    const user = userEvent.setup();
    vi.spyOn(notifications, "markRead").mockRejectedValue(new Error("offline"));
    render(<NotificationsPage />);
    await user.click(await screen.findByRole("button", { name: "Mark read: New connect request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("offline");
    expect(screen.getByRole("button", { name: "Mark read: New connect request" })).toBeInTheDocument();
  });
  it("mark all read clears every dot with a toast, then shows the caught-up state on an empty list", async () => {
    const user = userEvent.setup();
    render(<><NotificationsPage /><Toaster /></>);
    await user.click(await screen.findByRole("button", { name: "Mark all read" }));
    expect(screen.queryAllByRole("button", { name: /^Mark read/ })).toHaveLength(0);
    expect(await screen.findByText("All notifications marked read")).toBeInTheDocument();
  });
  it("an empty filter says what would show up there and leads back to all (M32)", async () => {
    const user = userEvent.setup();
    render(<NotificationsPage />);
    await user.click(await screen.findByRole("tab", { name: /Groups/ }));
    expect(screen.getByText("No group news")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "See all notifications" }));
    expect(screen.getByRole("tab", { name: /All/ })).toHaveAttribute("aria-selected", "true");
  });
  it("shows the actor's avatar only when the API names one, and the time without a source label (M31)", async () => {
    render(<NotificationsPage />);
    await screen.findByText("Lin mentioned you");
    const rows = Array.from(document.querySelectorAll(".notif-row"));
    const req = rows.find((r) => r.textContent?.includes("New connect request"))!;
    const mention = rows.find((r) => r.textContent?.includes("Lin mentioned you"))!;
    expect(req.querySelector(".notif-icon-actor")).not.toBeNull();
    expect(mention.querySelector(".notif-icon-actor")).toBeNull(); // actor null: a glyph, never a guessed person
    expect(mention.querySelector(".notif-meta")?.textContent).not.toMatch(/Chat|Agora|Feed/);
  });
  it("labels a feed kind without a title and never shows a raw kind key", async () => {
    mockDb().notifications = [
      { id: "x1", kind: "feed.quote", source: "feed", title: "", body: "", data: {}, read: false, created_at: new Date().toISOString(), actor: null },
      { id: "x2", kind: "brand.new_kind", source: "agora", title: "", body: "", data: {}, read: true, created_at: new Date(Date.now() - 3 * 86_400_000).toISOString(), actor: null },
    ];
    render(<NotificationsPage />);
    expect(await screen.findByText("Someone quoted your post")).toBeInTheDocument();
    expect(screen.getByText("New activity")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/feed\.quote|brand\.new_kind/);
    expect(screen.getByRole("heading", { name: "Today" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "This week" })).toBeInTheDocument();
  });
  it("an empty list says you are caught up, with a settings link", async () => {
    mockDb().notifications = [];
    render(<NotificationsPage />);
    expect(await screen.findByText("You're all caught up")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Notification settings" })[0]).toHaveAttribute("href", "/settings/notifications");
  });
});

describe("invite links pasted into the join form (C3)", () => {
  it.each([
    ["https://agora.example/join/0123456789abcdef0123456789abcdef", { kind: "id", id: "0123456789abcdef0123456789abcdef" }],
    ["  https://agora.example/join/g_bayes?utm=x  ", { kind: "id", id: "g_bayes" }],
    ["agora.example/chats/g_bayes", { kind: "id", id: "g_bayes" }],
    ["/join/g_bayes", { kind: "id", id: "g_bayes" }],
    ["https://agora.example/groups?group=g_reef", { kind: "id", id: "g_reef" }],
    ["https://agora.example/join/lk1.AbCdEfGhIjKlMnOpQrSt", { kind: "token", token: "lk1.AbCdEfGhIjKlMnOpQrSt" }],
    ["g_bayes", { kind: "id", id: "g_bayes" }],
    ["reef ecology", { kind: "name", q: "reef ecology" }],
    ["   ", { kind: "empty" }],
  ] as const)("%s", (input, out) => {
    expect(parseGroupRef(input)).toEqual(out);
  });
});
