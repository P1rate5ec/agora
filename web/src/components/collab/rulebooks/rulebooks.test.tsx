import { beforeEach, describe, expect, it, vi } from "vitest";
import { configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { rulebooks } from "./api";
import { toParams } from "./ProposeForm";
import { GroupRulebook, RulebooksScreen } from "./RulebooksScreen";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/rulebooks", useSearchParams: () => new URLSearchParams() }));
// The shared machine can be slow: wait longer before calling something missing.
configure({ asyncUtilTimeout: 8000 });
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });

const show = () => render(<GroupRulebook groupId="g_bayes" />);

describe("Rulebooks screen", { timeout: 40_000 }, () => {
  it("says it is not legal advice and shows the rulebook in force with shares by name, with no axe violations", async () => {
    const { container } = render(<><RulebooksScreen /></>);
    expect(screen.getByRole("note")).toHaveTextContent("Not legal advice");
    const { container: inner } = show();
    const shares = await screen.findByRole("list", { name: "Shares today" });
    expect(within(shares).getByText("Lin Haoran")).toBeInTheDocument();
    await screen.findByRole("list", { name: "Shares of Prior sensitivity scripts" });
    await screen.findByRole("table");
    expect(await axeViolations(container)).toEqual([]);
    expect(await axeViolations(inner)).toEqual([]);
  });

  it("previews a change by name, starts a vote, lets you vote and withdraw", async () => {
    const propose = vi.spyOn(rulebooks, "propose");
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("radio", { name: /Funder or employer first/ }));
    const button = screen.getByRole("button", { name: "Put it to a vote" });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText("Funder or employer"), "City Fund");
    await user.type(screen.getByLabelText("Their share (percent)"), "40");
    const table = await screen.findByRole("table");
    await waitFor(() => expect(within(table).getByRole("row", { name: /City Fund/ })).toHaveTextContent("40%"));
    await user.click(button);
    await user.click(screen.getByRole("button", { name: "Start the vote" }));
    expect(propose.mock.calls[0]![2]).toMatchObject({ funder_name: "City Fund", funder_bps: 4000, objection_days: 10 });
    const changes = await screen.findByRole("list", { name: "What this vote would change" });
    expect(changes).toHaveTextContent("By contribution → Funder or employer first");
    expect(screen.getByRole("link", { name: "See this vote in Governance" })).toHaveAttribute("href", "/governance");
    await user.click(await screen.findByRole("button", { name: "Vote yes" }));
    expect(await screen.findByText(/You voted yes/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Withdraw proposal" }));
    await user.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByRole("heading", { name: "Propose a change" })).toBeInTheDocument();
  });

  it("objects to a title from the list and takes the objection back", async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("button", { name: "Object to these shares" }));
    await user.type(screen.getByLabelText("Why these shares are wrong"), "I wrote most of it");
    await user.click(screen.getByRole("button", { name: "Send objection" }));
    expect(await screen.findByText("In dispute")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: /Objections to/ })).toHaveTextContent("You: I wrote most of it");
    await user.click(screen.getByRole("button", { name: "Withdraw my objection" }));
    await user.click(screen.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(screen.getByRole("list", { name: /Objections to/ })).toHaveTextContent("(withdrawn)"));
  });

  it("compares two versions and records an acknowledgement", async () => {
    const user = userEvent.setup();
    show();
    const { chooseOption } = await import("@/test/select");
    await chooseOption(await screen.findByLabelText("From"), "rb_1", user);
    await chooseOption(screen.getByLabelText("To"), "rb_2", user);
    expect(screen.getByRole("list", { name: "Differences" })).toHaveTextContent("Equal shares → By contribution");
    await user.click(screen.getByText("Record an acknowledgement"));
    await user.type(screen.getByLabelText("Office"), "Research office");
    await user.type(screen.getByLabelText("What they acknowledged"), "Noted.");
    await user.type(screen.getByLabelText("Date"), "2026-01-05");
    await user.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByText(/Agora has not checked it/)).toBeInTheDocument();
  });

  it("shows server errors, and a plain message when the feature is off", async () => {
    vi.spyOn(rulebooks, "object").mockRejectedValue(new ApiError(409, "the objection window has closed; open a dispute instead"));
    const user = userEvent.setup();
    const first = show();
    await user.click(await screen.findByRole("button", { name: "Object to these shares" }));
    await user.type(screen.getByLabelText("Why these shares are wrong"), "x");
    await user.click(screen.getByRole("button", { name: "Send objection" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("window has closed");
    first.unmount();
    vi.spyOn(rulebooks, "overview").mockRejectedValue(new ApiError(404, "feature not enabled"));
    show();
    expect(await screen.findByText(/not enabled yet/)).toBeInTheDocument();
  });

  it("says what is missing before anything is sent", () => {
    const d = { template: "funder_first" as const, days: "0", exit: "keep_existing" as const, notice: "", weights: { code: "1" }, lab: "", funder: "", funderPercent: "" };
    expect(toParams(d)).toEqual({ problem: expect.stringContaining("1 to 90") });
    expect(toParams({ ...d, days: "5" })).toEqual({ problem: expect.stringContaining("funder") });
    expect(toParams({ ...d, days: "5", funder: "F", funderPercent: "101" })).toEqual({ problem: expect.stringContaining("between") });
    expect(toParams({ ...d, template: "lab_owned" as never, days: "5" })).toEqual({ problem: expect.stringContaining("lab") });
  });
});
