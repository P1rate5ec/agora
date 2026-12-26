import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PilotMatchPage from "@/app/(app)/pilot-match/page";
import { pilotmatch } from "@/lib/api/pilotmatch";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { InviteDetail } from "../LabInvite";
import { MakerPilotDetail } from "../MakerPilot";
import { PilotForm } from "../PilotForm";

let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/pilot-match", useSearchParams: () => new URLSearchParams(query) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); query = ""; });

describe("Pilot Match for labs", () => {
  it("accepts only after the terms are ticked, then checks in and gives a verdict", async () => {
    const user = userEvent.setup();
    const feedback = vi.spyOn(pilotmatch, "sendFeedback");
    const { container } = render(<InviteDetail id="pi_1" />);
    const yes = await screen.findByRole("button", { name: "Try this tool" });
    expect(yes).toBeDisabled();
    expect(screen.getByText("Images are deleted from our server after 30 days.")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("checkbox", { name: /I read the terms/ }));
    await user.click(yes);
    const form = await screen.findByRole("form", { name: "Check in" });
    await user.click(within(form).getByRole("radio", { name: "Stuck" }));
    await user.type(within(form).getByLabelText(/Note/), "The upload stops at 80 images.");
    await user.click(within(form).getByRole("button", { name: "Check in" }));
    expect(await screen.findByText("The upload stops at 80 images.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Your verdict" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Finish the pilot" }));
    const verdict = screen.getByRole("form", { name: "Your verdict" });
    await user.click(within(verdict).getByRole("switch", { name: /Publish a short verdict/ }));
    expect(within(verdict).getByRole("button", { name: "Send the verdict" })).toBeDisabled();
    await user.type(within(verdict).getByLabelText("Verdict for everyone"), "Fast, but needs a big screen.");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(verdict).getByRole("button", { name: "Send the verdict" }));
    expect(feedback).toHaveBeenCalledWith("pi_1", expect.objectContaining({ outcome: "worked", publish_verdict: true, verdict_text: "Fast, but needs a big screen." }));
    expect(await screen.findByRole("button", { name: "Change or unpublish" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Check in" })).not.toBeInTheDocument();
  });

  it("a member who is not an admin sees who decides", async () => {
    const v = await pilotmatch.invite("pi_1");
    vi.spyOn(pilotmatch, "invite").mockResolvedValue({ ...v, i_can_answer: false });
    render(<InviteDetail id="pi_1" />);
    expect(await screen.findByText(/An admin of Bayesian Methods Reading Group says yes or no/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try this tool" })).not.toBeInTheDocument();
  });

  it("lab settings: how many a month, and off", async () => {
    query = "tab=labs";
    const user = userEvent.setup();
    const set = vi.spyOn(pilotmatch, "setLab");
    const { container } = render(<PilotMatchPage />);
    await chooseOption(await screen.findByLabelText("At most this many a month"), "4", user);
    await waitFor(() => expect(set).toHaveBeenCalledWith("g_bayes", true, 4));
    expect(await axeViolations(container)).toEqual([]);
    await waitFor(() => expect(screen.getByRole("switch")).toBeEnabled());
    await user.click(screen.getByRole("switch", { name: /Offer us tools/ }));
    await waitFor(() => expect(set).toHaveBeenLastCalledWith("g_bayes", false, 4));
  });
});

describe("Pilot Match for makers", () => {
  it("saves a draft with payment off and says where data stays", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(pilotmatch, "create");
    const done = vi.fn();
    const { container } = render(<PilotForm onDone={done} onCancel={() => {}} />);
    await user.type(screen.getByLabelText("Name of the tool"), "Net counter");
    await user.type(screen.getByLabelText("What does it do?"), "Counts plankton in net samples.");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/where the lab's data stays/);
    await user.type(screen.getByLabelText(/Where does the lab/), "On your laptop.");
    expect(screen.queryByLabelText(/Payment per lab/)).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(create.mock.calls[0]![0]).toMatchObject({ target_labs: 3, offers: { free_access: true, payment_minor: 0 }, data_terms: { where_data_stays: "On your laptop.", evaluation: "none" }, window_end: null });
  });

  it("shows lab names only after a yes, and opens a draft", async () => {
    const user = userEvent.setup();
    const { unmount, container } = render(<MakerPilotDetail id="pl_1" />);
    expect(await screen.findByText("Coastal Monitoring Lab", { selector: "h3" })).toBeInTheDocument();
    expect(screen.getByText("You see the name when they say yes.")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    unmount();
    render(<MakerPilotDetail id="pl_2" />);
    await user.click(await screen.findByRole("button", { name: "Look for labs" }));
    expect(await screen.findByText("Looking for labs")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change the draft" })).not.toBeInTheDocument();
  });
});

describe("notifications open the record", () => {
  const link = (kind: string, data: Record<string, unknown>) => notificationLink({ id: "n", kind, source: "agora", title: "", body: "", data, read: false, created_at: "" } as Notification);
  it.each([
    ["missingpiece.ping", { request_id: "r1" }, "/missing-piece/r1"],
    ["missingpiece.invited", { request_id: "r1", group_id: "g1" }, "/missing-piece/r1"],
    ["missingpiece.team_invite", { invite_id: "t1" }, "/opportunities?tab=invites"],
    ["missingpiece.team_answer", { invite_id: "t1" }, "/opportunities?tab=teams"],
    ["missingpiece.team_ask", { ask_id: "a1", opportunity_id: "o1" }, "/opportunities?tab=invites"],
    ["missingpiece.team_interest", { ask_id: "a1", opportunity_id: "o1" }, "/opportunities?tab=teams"],
    ["missingpiece.replication_result", { challenge_id: "c1", result_id: "x" }, "/replicate/c1"],
    ["pilotmatch.invite", { invite_id: "i1" }, "/pilot-match/invites/i1"],
    ["pilotmatch.checkin", { invite_id: "i1", pilot_id: "p1" }, "/pilot-match/p1"],
  ])("%s", (kind, data, href) => expect(link(kind, data)).toBe(href));
});
