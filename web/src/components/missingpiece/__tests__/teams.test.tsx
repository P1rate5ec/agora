import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import OpportunitiesPage from "@/app/(app)/opportunities/page";
import ReplicatePage from "@/app/(app)/replicate/page";
import { opportunities, replications } from "@/lib/api/missingpiece";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { ReplicationDetail } from "../ReplicationDetail";

let query = "";
const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/opportunities", useSearchParams: () => new URLSearchParams(query) }));
beforeEach(() => { vi.restoreAllMocks(); push.mockClear(); setMockMode(true); resetMock(); query = ""; });

describe("Opportunities", () => {
  it("finds a team for a call and shows who was asked", async () => {
    const user = userEvent.setup();
    const team = vi.spyOn(opportunities, "team");
    const { container } = render(<OpportunitiesPage />);
    const card = (await screen.findByText("Workshop on ocean model uncertainty")).closest("article")!;
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(card).getByRole("button", { name: "Find a team" }));
    const sheet = await screen.findByRole("dialog", { name: "Find a team" });
    await user.click(await within(sheet).findByRole("checkbox", { name: /Lin Haoran/ }));
    expect(await axeViolations(sheet)).toEqual([]);
    await user.click(within(sheet).getByRole("button", { name: "Invite 1" }));
    expect(team).toHaveBeenCalledWith("op_2", ["u_lin"], "");
    const people = await screen.findByRole("list", { name: /People asked for/ });
    expect(within(people).getByText("Waiting")).toBeInTheDocument();
  });

  it("answers a team invite", async () => {
    query = "tab=invites";
    const user = userEvent.setup();
    const answer = vi.spyOn(opportunities, "answer");
    render(<OpportunitiesPage />);
    await user.click(await screen.findByRole("button", { name: "Join the team" }));
    expect(answer).toHaveBeenCalledWith("ti_1", true);
    expect(await screen.findByText("No team invites")).toBeInTheDocument();
  });

  it("shares a call and checks the link first", async () => {
    query = "tab=share";
    const user = userEvent.setup();
    const create = vi.spyOn(opportunities, "create");
    render(<OpportunitiesPage />);
    await user.type(screen.getByLabelText("Title"), "Field school");
    await user.type(screen.getByLabelText("Link (optional)"), "example.org");
    await user.click(screen.getByRole("button", { name: "Share it" }));
    expect(screen.getByRole("alert")).toHaveTextContent("https://");
    await user.clear(screen.getByLabelText("Link (optional)"));
    await user.click(screen.getByRole("button", { name: "Share it" }));
    await waitFor(() => expect(create).toHaveBeenCalledWith({ kind: "grant", title: "Field school", description: "", fields: [], deadline: null, url: "" }));
    expect(await screen.findByText("Field school")).toBeInTheDocument();
  });
});

describe("Replicate This", () => {
  it("posts a challenge", async () => {
    query = "tab=new";
    const user = userEvent.setup();
    const { container } = render(<ReplicatePage />);
    await user.type(screen.getByLabelText("The finding, in one line"), "Blooms move earlier");
    await user.type(screen.getByLabelText("Which one?"), "10.5555/x");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Post the challenge" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/replicate\/rc_new/)));
  });

  it("reports a result once", async () => {
    const user = userEvent.setup();
    const report = vi.spyOn(replications, "report");
    const { container } = render(<ReplicationDetail id="rc_1" />);
    await user.click(await screen.findByRole("button", { name: "Report your result" }));
    expect(await axeViolations(container)).toEqual([]);
    const sheet = await screen.findByRole("dialog", { name: "Report your result" });
    await user.click(within(sheet).getByRole("radio", { name: "Different" }));
    await user.type(within(sheet).getByLabelText(/What did you do/), "No transfer seen.");
    await user.type(within(sheet).getByLabelText(/Fingerprints/), "abc");
    await user.click(within(sheet).getByRole("button", { name: "Send report" }));
    expect(within(sheet).getByRole("alert")).toHaveTextContent("SHA-256");
    await user.clear(within(sheet).getByLabelText(/Fingerprints/));
    await user.click(within(sheet).getByRole("button", { name: "Send report" }));
    expect(report).toHaveBeenCalledWith("rc_1", { outcome: "not_replicated", report: "No transfer seen.", artifact_hashes: [] });
    expect(await screen.findByText("You reported on this.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Report your result" })).not.toBeInTheDocument();
  });

  it("the author answers a report and cannot report on their own work", async () => {
    const user = userEvent.setup();
    render(<ReplicationDetail id="rc_mine" />);
    await user.click(await screen.findByRole("button", { name: "Answer" }));
    await user.type(screen.getByLabelText(/Your answer/), "Thank you.");
    await user.click(screen.getByRole("button", { name: "Save answer" }));
    expect(await screen.findByText("You answered")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Report your result" })).not.toBeInTheDocument();
  });
});
