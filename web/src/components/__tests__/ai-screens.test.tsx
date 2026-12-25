import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { agents } from "@/lib/api";
import { ApiError, http, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { resetFeatures, setMockFeatures } from "@/lib/api/mock/features";
import { mockAi } from "@/lib/api/mock/agents";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { Approvals } from "@/components/approvals/Approvals";
import { MyAi } from "@/components/agents/MyAi";
import { RoomsHome, RoomView } from "@/components/agents/Rooms";
import { PickGroup } from "@/components/agents/PickGroup";
import { chooseOption } from "@/test/select";

const push = vi.fn();
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }), useSearchParams: () => new URLSearchParams(), usePathname: () => "/agents", useParams: () => ({}),
}));

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures({ agents: "labs", byoagent: "labs" }); });
afterEach(() => { setMockMode(null); resetFeatures(); vi.restoreAllMocks(); });

/** Nothing on screen may be a raw id or an enum value. */
function expectNoRawValues() {
  expect(document.body.textContent).not.toMatch(/\b(u_|g_|ap_|agent_|connect_request|intro_note|humans_only|in_app)\w*/);
}

describe("approvals", () => {
  it("shows both kinds of draft with the full text, who wrote it and where it goes", async () => {
    render(<Approvals />);
    const post = (await screen.findByRole("heading", { name: "Post in a group" })).closest("li")!;
    expect(within(post).getByLabelText(/Draft/)).toHaveValue("Weekly reading list: two papers on hierarchical models.");
    expect(post).toHaveTextContent("Goes to: Bayesian Methods Reading Group, topic “reading”");
    expect(post).toHaveTextContent("your Agora assistant");
    expect(post).toHaveTextContent(/Expires/);
    const ask = screen.getByRole("heading", { name: "Send a connect request" }).closest("li")!;
    expect(ask).toHaveTextContent("Written by Claude (an AI app you connected)");
    expect(ask).toHaveTextContent("Goes to: Kwame Mensah");
    expectNoRawValues();
  });

  it("approves the edited text only after a second step, and says what happened", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(http, "post");
    render(<Approvals />);
    const card = (await screen.findByRole("heading", { name: "Post in a group" })).closest("li")!;
    const box = within(card).getByLabelText(/Draft/);
    await user.clear(box);
    await user.type(box, "My own words");
    await user.click(within(card).getByRole("button", { name: "Approve my version" }));
    expect(spy).not.toHaveBeenCalled();
    expect(card).toHaveTextContent("Post in a group under your name: Bayesian Methods Reading Group, topic “reading”. Go ahead?");
    await user.click(within(card).getByRole("button", { name: "Yes, approve" }));
    expect(spy).toHaveBeenCalledWith("/agents/approvals/ap_1/approve", { text: "My own words" });
    expect(await screen.findByText(/^Done: post in a group/)).toBeInTheDocument();
  });

  it("rejects, and keeps the draft with the reason when the server refuses", async () => {
    const user = userEvent.setup();
    render(<Approvals />);
    const card = (await screen.findByRole("heading", { name: "Send a connect request" })).closest("li")!;
    vi.spyOn(agents, "approve").mockRejectedValueOnce(new ApiError(403, "You can no longer contact this person."));
    await user.click(within(card).getByRole("button", { name: "Approve" }));
    await user.click(within(card).getByRole("button", { name: "Yes, approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You can no longer contact this person.");
    const again = screen.getByRole("heading", { name: "Send a connect request" }).closest("li")!;
    await user.click(within(again).getByRole("button", { name: "Reject" }));
    await user.click(within(again).getByRole("button", { name: "Reject it" }));
    expect(await screen.findByText("Rejected. Nothing was sent.")).toBeInTheDocument();
  });

  it("cannot be approved when the server says why not, and works when one of the two lists is off", async () => {
    mockAi().approvals[0]!.fail_reason = "The group no longer allows AI posts.";
    const real = http.get;
    vi.spyOn(http, "get").mockImplementation((path, query) =>
      (path === "/byoagent/approvals" ? Promise.reject(new ApiError(404, "Not found")) : real(path, query)) as ReturnType<typeof real>);
    render(<Approvals />);
    const card = (await screen.findByRole("heading", { name: "Post in a group" })).closest("li")!;
    expect(card).toHaveTextContent("The group no longer allows AI posts.");
    expect(within(card).getByRole("button", { name: "Approve" })).toBeDisabled();
  });
});

describe("My AI", () => {
  it("is off until turned on, then offers setup and drafts by name", async () => {
    const user = userEvent.setup();
    render(<MyAi />);
    const on = await screen.findByRole("switch", { name: "Turn AI on for me" });
    expect(on).not.toBeChecked();
    expect(screen.getByText(/From your profile: your name, research fields, topics, open questions/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Set up my assistant" })).toBeNull();
    await user.click(on);
    await user.click(await screen.findByRole("button", { name: "Set up my assistant" }));
    await screen.findByRole("heading", { name: "Ask for a draft" });
    const draftIt = screen.getByRole("button", { name: "Draft it" });
    expect(draftIt).toBeDisabled();
    await chooseOption(screen.getByLabelText("Group"), "g_bayes", user);
    await user.type(screen.getByLabelText("What should it say?"), "Invite people");
    const spy = vi.spyOn(http, "post");
    await user.click(draftIt);
    expect(spy).toHaveBeenCalledWith("/agents/personal/drafts", { kind: "post", instructions: "Invite people", group_id: "g_bayes" });
    expect(await screen.findByText("The draft is waiting in AI drafts.")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Intro note" }));
    await chooseOption(screen.getByLabelText("To"), "u_lin", user);
    await user.click(screen.getByRole("button", { name: "Draft it" }));
    expect(spy).toHaveBeenLastCalledWith("/agents/personal/drafts", { kind: "intro_note", instructions: "", target_user_id: "u_lin" });
    expectNoRawValues();
  });

  it("writes a brief, suggests people by name and shows the activity in words", async () => {
    const user = userEvent.setup();
    Object.assign(mockAi(), { personal: { id: "agent_1", name: "Ada's assistant" } });
    mockAi().settings.ai_opt_in = true;
    render(<MyAi />);
    await user.click(await screen.findByRole("button", { name: "Write a brief" }));
    expect(await screen.findByRole("region", { name: "Brief" })).toHaveTextContent("priors for sparse counts");
    await user.click(screen.getByRole("button", { name: "Suggest people" }));
    expect(await screen.findByRole("link", { name: "Sofía Ramírez" })).toHaveAttribute("href", "/profile/u_sofia");
    expect(screen.getByText(/Drafted something for you/)).toBeInTheDocument();
    expectNoRawValues();
  });

  it("compares notes with a person picked by name and shows the report", async () => {
    const user = userEvent.setup();
    Object.assign(mockAi(), { personal: { id: "agent_1", name: "Ada's assistant" } });
    Object.assign(mockAi().settings, { ai_opt_in: true, allow_prescreen: true });
    render(<MyAi />);
    await user.click(await screen.findByRole("button", { name: "Add Lin Haoran" }));
    await user.click(screen.getByRole("button", { name: "Start" }));
    const report = await screen.findByRole("region", { name: "Report with Lin Haoran" }, { timeout: 5000 });
    expect(await within(report).findByText("Looks worth a talk.", {}, { timeout: 6000 })).toBeInTheDocument();
  }, 15_000);
});

describe("what assistants remember", () => {
  it("shows my own questions and answers, and clears one or all after a second step", async () => {
    const user = userEvent.setup();
    const del = vi.spyOn(http, "del");
    render(<MyAi />);
    const box = await screen.findByRole("region", { name: "What assistants remember" });
    const list = await within(box).findByRole("list", { name: "What assistants remember" });
    expect(list).toHaveTextContent("Bayesian Methods Reading Group asked in the group");
    expect(list).toHaveTextContent("You: Which prior did we settle on?");
    expect(list).toHaveTextContent("Assistant: A half-normal on the scale.");
    expect(list).toHaveTextContent("Sparse Counts Lab asked privately");
    await user.click(within(list).getAllByRole("button", { name: "Clear" })[0]!);
    expect(del).not.toHaveBeenCalled();
    await user.click(within(list).getByRole("button", { name: "Yes, clear" }));
    expect(del).toHaveBeenLastCalledWith("/agents/memory/mem_1");
    await vi.waitFor(() => expect(box).not.toHaveTextContent("Bayesian"));
    expect(within(box).queryByRole("button", { name: "Clear everything" })).toBeNull();  // one left: its own button does it
    expectNoRawValues();
  });

  it("clears everything at once, and says when there is nothing", async () => {
    const user = userEvent.setup();
    render(<MyAi />);
    const box = await screen.findByRole("region", { name: "What assistants remember" });
    await user.click(await within(box).findByRole("button", { name: "Clear everything" }));
    await user.click(within(box).getByRole("button", { name: "Yes, clear everything" }));
    expect(await within(box).findByText("Nothing. No assistant remembers anything about you.")).toBeInTheDocument();
  });

  it("says in one sentence why no AI works", async () => {
    mockAi().notice = "Agora has used all of its AI for today. It starts again at midnight UTC.";
    render(<MyAi />);
    expect(await screen.findByText(/Agora has used all of its AI for today/)).toBeInTheDocument();
  });
});

describe("AI study rooms", () => {
  it("shows what an invitation shares and accepts it", async () => {
    const user = userEvent.setup();
    render(<RoomsHome />);
    const invite = await screen.findByRole("listitem", { name: "Priors for sparse counts" });
    expect(invite).toHaveTextContent("The room will see: research fields, topics");
    await user.click(within(invite).getByRole("button", { name: "Accept" }));
    expect(await screen.findByText("Your assistant joined the room.")).toBeInTheDocument();
  });

  it("creates a room with people picked by name", async () => {
    const user = userEvent.setup();
    render(<RoomsHome />);
    await user.type(screen.getByLabelText("Room name"), "Counts");
    await user.type(screen.getByLabelText("Question to work on"), "Which prior?");
    await user.click(await screen.findByRole("button", { name: "Add Lin Haoran" }));
    const spy = vi.spyOn(http, "post");
    await user.click(screen.getByRole("button", { name: "Create room" }));
    expect(spy).toHaveBeenCalledWith("/agents/rooms", { name: "Counts", question: "Which prior?", user_ids: ["u_lin"], include_mine: true, max_rounds: 3 });
    expect(push).toHaveBeenCalledWith("/agents/rooms/room_1");
  });

  it("says why it cannot run yet, then runs and shows the conversation", async () => {
    const user = userEvent.setup();
    const room = await agents.createRoom({ name: "Counts", question: "Which prior?", user_ids: ["u_lin"], include_mine: true, max_rounds: 1 });
    const view = render(<RoomView roomId={room.group_id} />);
    expect(await screen.findByText("Waiting for people to accept.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run one round" })).toBeDisabled();
    view.unmount();
    Object.assign(mockAi().rooms[0]!, { can_run: true, wait_reason: null });
    render(<RoomView roomId={room.group_id} />);
    await user.click(await screen.findByRole("button", { name: "Run one round" }));
    expect(await screen.findByText(/Both assistants favour shrinkage priors/, {}, { timeout: 6000 })).toBeInTheDocument();
    expectNoRawValues();
  }, 15_000);
});

describe("group assistant", () => {
  it("says what it can read, answers, and lets an admin turn it off", async () => {
    const user = userEvent.setup();
    render(<PickGroup />);
    await chooseOption(await screen.findByLabelText("Group"), "g_bayes", user);
    expect(await screen.findByText(/written after AI was allowed here/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Ask the assistant"), "What did we decide?");
    await user.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByRole("region", { name: "Answer" })).toHaveTextContent("Only you can see this answer.");
    await user.click(screen.getByRole("switch", { name: "Assistant in this group" }));
    expect(await screen.findByText("The assistant is off.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Ask the assistant")).toBeNull();
    expectNoRawValues();
  });
});

describe("notifications open the right screen", () => {
  const link = (kind: string, data: Record<string, unknown>) => notificationLink({ id: "n", kind, title: "", body: "", data, read: false, created_at: "" } as Notification);
  it.each([
    ["agents.approval", { approval_id: "a" }, "/approvals"],
    ["agents.brief", { brief_id: "br_1" }, "/agents?brief=br_1"],
    ["agents.prescreen", { prescreen_id: "p" }, "/agents?prescreen=p"],
    ["agents.room_invite", { group_id: "g" }, "/agents/rooms"],
    ["agents.room_summary", { group_id: "g" }, "/agents/rooms/g"],
    ["bots.installed", { group_id: "g" }, "/chats/g"],
    ["bots.failing", { bot_id: "b" }, "/bots/b"],
  ])("%s", (kind, data, to) => expect(link(kind, data)).toBe(to));
});
