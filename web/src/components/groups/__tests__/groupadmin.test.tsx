// Group admin tools that had a route but no screen: make/remove an admin, archive the group, and the group's
// reputation switch (services/agora/modules/groups/router.py, reputation/router.py).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MembersSheet } from "../GroupMembers";
import { ArchiveGroupSheet } from "../GroupActions";
import { GroupRecognition } from "../GroupRecognition";
import { groups } from "@/lib/api";
import { reputation } from "@/lib/api/reputation";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import type { Group, GroupMember } from "@/lib/api/groups";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/chats/g1/manage", useSearchParams: () => new URLSearchParams() }));

const MEMBERS: GroupMember[] = [
  { user_id: "u_admin", display_name: "Ada Admin", is_agent: false, role: "admin" },
  { user_id: "u_mem", display_name: "Mo Member", is_agent: false, role: "member" },
  { user_id: "a_bot", display_name: "Helper", is_agent: true, role: "member" },
] as GroupMember[];
const GROUP = { id: "g1", name: "Soil Carbon", description: "", kind: "group", ai_policy: "humans_only", status: "active",
  member_count: 3, max_members: 50, my_role: "admin" } as Group;

beforeEach(() => { setMockMode(true); resetMock(); push.mockReset(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

describe("group roles", () => {
  it("makes a member an admin only after confirming", async () => {
    const set = vi.spyOn(groups, "setRole").mockResolvedValue({ user_id: "u_mem", role: "admin" });
    const changed = vi.fn();
    render(<MembersSheet open onClose={() => {}} members={MEMBERS} groupId="g1" canManage onChange={changed} />);
    await userEvent.click(screen.getByRole("button", { name: "Actions for Mo Member" }));
    await userEvent.click(screen.getByRole("button", { name: "Make admin" }));
    expect(set).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Make Mo Member an admin?" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Make admin" }));
    expect(set).toHaveBeenCalledWith("g1", "u_mem", "admin");
    expect(changed).toHaveBeenCalled();
  });

  it("offers an admin only 'Remove as admin' and says plainly when they are the last one", async () => {
    vi.spyOn(groups, "setRole").mockRejectedValue(new ApiError(409, "a group needs at least one admin"));
    render(<MembersSheet open onClose={() => {}} members={MEMBERS} groupId="g1" canManage />);
    await userEvent.click(screen.getByRole("button", { name: "Actions for Ada Admin" }));
    expect(screen.queryByRole("button", { name: "Ban from group" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Remove as admin" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove as admin" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A group needs at least one admin. Make someone else an admin first.");
  });

  it("never offers to make an AI agent an admin", async () => {
    render(<MembersSheet open onClose={() => {}} members={MEMBERS} groupId="g1" canManage />);
    await userEvent.click(screen.getByRole("button", { name: "Actions for Helper" }));
    expect(screen.queryByRole("button", { name: "Make admin" })).toBeNull();
    expect(screen.getByRole("button", { name: "Remove from group" })).toBeInTheDocument();
  });

  it("the mock keeps at least one admin", async () => {
    const mine = await groups.mine();
    const gid = mine[0]!.id;
    const ms = await groups.members(gid);
    const admins = ms.filter((m) => m.role === "admin");
    if (admins.length === 1) {
      await expect(groups.setRole(gid, admins[0]!.user_id, "member")).rejects.toMatchObject({ status: 409 });
    }
    const other = ms.find((m) => m.role !== "admin" && !m.is_agent);
    if (other) expect((await groups.setRole(gid, other.user_id, "admin")).role).toBe("admin");
  });
});

describe("archive group", () => {
  it("archives only after confirming, then returns to Chats", async () => {
    const arch = vi.spyOn(groups, "archive").mockResolvedValue({ ...GROUP, status: "archived" });
    render(<ArchiveGroupSheet group={GROUP} open onClose={() => {}} />);
    expect(screen.getByText(/cannot be undone here/)).toBeInTheDocument();
    expect(arch).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Archive group" }));
    expect(arch).toHaveBeenCalledWith("g1");
    expect(push).toHaveBeenCalledWith("/chats");
  });

  it("keeps the sheet open with a plain message when it fails", async () => {
    vi.spyOn(groups, "archive").mockRejectedValue(new Error(""));
    render(<ArchiveGroupSheet group={GROUP} open onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Archive group" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not archive the group. Try again.");
    expect(push).not.toHaveBeenCalled();
  });
});

describe("reputation in a group", () => {
  it("shows the switch on by default and saves a change", async () => {
    const set = vi.spyOn(reputation, "setGroupRecognition");
    render(<GroupRecognition groupId="g1" />);
    const sw = await screen.findByRole("switch", { name: "Count reputation in this group" });
    expect(sw).toBeChecked();
    await userEvent.click(sw);
    expect(set).toHaveBeenCalledWith("g1", false);
    expect(await screen.findByRole("switch", { name: "Count reputation in this group" })).not.toBeChecked();
    expect((await reputation.groupRecognition("g1")).recognition_enabled).toBe(false);
  });

  it("offers a retry when the setting cannot be loaded", async () => {
    vi.spyOn(reputation, "groupRecognition").mockRejectedValue(new Error("boom"));
    render(<GroupRecognition groupId="g1" />);
    expect(await screen.findByText("Could not load this setting.")).toBeInTheDocument();
    expect(within(document.body).getByRole("button", { name: /try again|retry/i })).toBeInTheDocument();
  });
});

describe("interview before admitting", () => {
  it("opens an interview from a join request, shows rating counts and admits", async () => {
    const { JoinRequests } = await import("../../GroupMembership");
    const { requests } = await import("@/lib/api");
    vi.spyOn(groups, "joinRequests").mockResolvedValue([{ id: "jr1", user_id: "u_new", display_name: "Noor New", note: "I work on peat", created_at: "2026-12-01T00:00:00Z" }]);
    const start = vi.spyOn(requests, "startGroupInterview");
    const decide = vi.spyOn(requests, "decideGroupInterview");
    const changed = vi.fn();
    render(<JoinRequests groupId="g1" onChange={changed} />);
    await userEvent.click(await screen.findByRole("button", { name: "Interview Noor New first" }));
    expect(start).toHaveBeenCalledWith("g1", "u_new");
    expect(await screen.findByRole("status")).toHaveTextContent("Interview opened with Noor New");
    const list = await screen.findByRole("list", { name: "Interviews in progress" });
    expect(await within(list).findByText("Members' ratings so far: 2 good fit, 1 not a fit.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Interview Noor New first" })).toBeNull();
    await userEvent.click(within(list).getByRole("button", { name: "Admit Noor New" }));
    expect(decide).toHaveBeenCalledWith(expect.any(String), true);
    await vi.waitFor(() => expect(changed).toHaveBeenCalled());
    expect(screen.queryByRole("list", { name: "Interviews in progress" })).toBeNull();
  });

  it("explains why someone cannot be admitted yet", async () => {
    const { GroupInterviews } = await import("../GroupInterviews");
    const { requests } = await import("@/lib/api");
    vi.spyOn(requests, "groupInterviewRatings").mockResolvedValue({ yes: 0, no: 0 });
    vi.spyOn(requests, "decideGroupInterview").mockRejectedValue(new ApiError(409, "the newcomer has not accepted the interview invitation yet"));
    const state = { data: [{ id: "giv1", kind: "group", conversation_id: null, jitsi_url: null, status: "open", group_id: "g1", newcomer_id: "u_x" }],
      loading: false, error: null, reload: () => {}, setData: () => {} };
    render(<GroupInterviews state={state as never} names={{}} onDecided={() => {}} />);
    expect(await screen.findByText("No fit ratings from members yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Admit The newcomer" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("haven't accepted the interview invitation yet");
  });

  const IV = { id: "giv9", kind: "group", conversation_id: null as string | null, jitsi_url: "/meet/interview/giv9", status: "open", group_id: "g1", newcomer_id: "u_new" };
  const REQ = { id: "jr1", user_id: "u_new", display_name: "Noor New", note: "", created_at: "2026-12-01T00:00:00Z" };

  it("shows the chat link from the answer at once", async () => {
    const { JoinRequests } = await import("../../GroupMembership");
    const { requests } = await import("@/lib/api");
    vi.spyOn(groups, "joinRequests").mockResolvedValue([REQ]);
    const list = vi.spyOn(requests, "interviews").mockResolvedValue([]);
    vi.spyOn(requests, "startGroupInterview").mockResolvedValue({ ...IV, conversation_id: "77" });
    render(<JoinRequests groupId="g1" onChange={() => {}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Interview Noor New first" }));
    expect(await screen.findByRole("link", { name: "Open the interview chat" })).toHaveAttribute("href", expect.stringContaining("77"));
    expect(list).toHaveBeenCalledTimes(1);
  });

  it("says the chat is being opened, then shows its link without a page reload", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { JoinRequests } = await import("../../GroupMembership");
      const { CHAT_POLL_MS } = await import("../GroupInterviews");
      const { requests } = await import("@/lib/api");
      vi.spyOn(groups, "joinRequests").mockResolvedValue([REQ]);
      const list = vi.spyOn(requests, "interviews").mockResolvedValue([IV]);
      render(<JoinRequests groupId="g1" onChange={() => {}} />);
      expect(await screen.findByText("The interview chat is being opened…")).toBeInTheDocument();
      list.mockRejectedValueOnce(new Error("down")); // one failed look does not stop it, nor hide the row
      await act(() => vi.advanceTimersByTimeAsync(CHAT_POLL_MS));
      expect(screen.getByText("The interview chat is being opened…")).toBeInTheDocument();
      list.mockResolvedValue([{ ...IV, conversation_id: "77" }]);
      await act(() => vi.advanceTimersByTimeAsync(CHAT_POLL_MS * 2));
      expect(await screen.findByRole("link", { name: "Open the interview chat" })).toBeInTheDocument();
      const calls = list.mock.calls.length;
      await act(() => vi.advanceTimersByTimeAsync(120_000));
      expect(list).toHaveBeenCalledTimes(calls); // and then it stops asking
    } finally {
      vi.useRealTimers();
    }
  });

  it("refreshes the join requests after a no as well: the decision answered the request", async () => {
    const { JoinRequests } = await import("../../GroupMembership");
    const { requests } = await import("@/lib/api");
    const reqs = vi.spyOn(groups, "joinRequests").mockResolvedValueOnce([REQ]).mockResolvedValue([]);
    vi.spyOn(requests, "interviews").mockResolvedValue([{ ...IV, conversation_id: "77" }]);
    vi.spyOn(requests, "decideGroupInterview").mockResolvedValue({ ...IV, status: "closed", decision: "declined" });
    render(<JoinRequests groupId="g1" onChange={() => {}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Do not admit Noor New" }));
    expect(await screen.findByText("No requests right now")).toBeInTheDocument();
    expect(reqs).toHaveBeenCalledTimes(2);
  });

  it("says plainly why an admission was refused", async () => {
    const { interviewError } = await import("../GroupInterviews");
    const said = (m: string) => interviewError(new ApiError(409, m), "fallback");
    expect(said("group is full (limit 12)")).toMatch(/group is full/);
    expect(said("group is archived")).toMatch(/archived/);
    expect(said("this person can't be added to this group")).toBe("This person can't be added to this group.");
    expect(said("an interview with this person is already open")).toMatch(/already opened/);
  });
});

describe("share an update from a group", () => {
  it("posts the member's own words and says where it goes", async () => {
    const { ShareUpdateSheet } = await import("../GroupShare");
    const { feed } = await import("@/lib/api/feed");
    const share = vi.spyOn(feed, "shareGroupSummary");
    const onClose = vi.fn();
    render(<ShareUpdateSheet group={{ id: "g1", name: "Soil Carbon" }} open onClose={onClose} />);
    expect(screen.getByText(/A post on your own feed, under your name/)).toBeInTheDocument();
    expect(screen.getByText(/share only what the group is happy to make public/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Post update" }));
    expect(share).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Write the update first.");
    await userEvent.type(screen.getByLabelText("Update"), "We finished the first field season.");
    await userEvent.click(screen.getByRole("button", { name: "Post update" }));
    expect(share).toHaveBeenCalledWith("g1", "We finished the first field season.", "public");
    await vi.waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("never shows the moderation reason codes or a status code", async () => {
    const { ShareUpdateSheet } = await import("../GroupShare");
    const { feed } = await import("@/lib/api/feed");
    vi.spyOn(feed, "shareGroupSummary").mockRejectedValue(new ApiError(400, "text not allowed: violence"));
    render(<ShareUpdateSheet group={{ id: "g1", name: "Soil Carbon" }} open onClose={() => {}} />);
    await userEvent.type(screen.getByLabelText("Update"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Post update" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This text can't be posted.");
    expect(alert.textContent).not.toMatch(/400|violence/);
  });
});
