import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import axe from "axe-core";
import { ApiError, setMockMode } from "@/lib/api/http";
import { fieldVerdict } from "@/lib/api/fieldVerdict";
import { resetMock } from "@/lib/api/mock/router";
import { clearToasts } from "@/components/kit";
import { FieldVerdict } from "../fieldverdict/FieldVerdict";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/field-verdict", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });
afterEach(() => clearToasts());

describe("judging", () => {
  it("shows two answers, takes the vote and brings the next pair with focus on it", async () => {
    const vote = vi.spyOn(fieldVerdict, "vote");
    const user = userEvent.setup();
    render(<FieldVerdict start={null} />);
    expect(await screen.findByRole("article", { name: "Answer A" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Answer B" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "B is better" }));
    expect(vote).toHaveBeenCalledWith("mu_1", "B");
    expect(await screen.findByText(/minimum number of replicate mesocosms/)).toBeInTheDocument();
    expect(screen.getByText("Vote saved. Thank you.")).toBeInTheDocument();
    expect(screen.getByText("59 votes left today")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { name: "The question" })).toHaveFocus());
  });
  it("offers a reason to skip, and says when nothing is left", async () => {
    const skip = vi.spyOn(fieldVerdict, "skip");
    const user = userEvent.setup();
    render(<FieldVerdict start={null} />);
    for (const id of ["mu_1", "mu_2", "mu_3"]) {
      await user.click(await screen.findByRole("button", { name: "Skip or report" }));
      await user.click(await screen.findByRole("button", { name: "The question is unclear" }));
      await waitFor(() => expect(skip).toHaveBeenCalledWith(id, "unclear"));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
    expect(await screen.findByText("Nothing left to judge here")).toBeInTheDocument();
  });
  it("keeps the pair when the vote is not saved, and moves on when the pair was withdrawn", async () => {
    const vote = vi.spyOn(fieldVerdict, "vote").mockRejectedValueOnce(new ApiError(500, "Not saved")).mockRejectedValueOnce(new ApiError(409, "this match-up is no longer open"));
    const user = userEvent.setup();
    render(<FieldVerdict start={null} />);
    await user.click(await screen.findByRole("button", { name: "A is better" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not saved");
    await user.click(screen.getByRole("button", { name: "A is better" }));
    expect(await screen.findByText(/That pair was withdrawn/)).toBeInTheDocument();
    expect(vote).toHaveBeenCalledTimes(2);
  });
  it("explains the daily limit and who may judge", async () => {
    vi.spyOn(fieldVerdict, "matchUp").mockRejectedValue(new ApiError(429, "enough"));
    const { unmount } = render(<FieldVerdict start={null} />);
    expect(await screen.findByText("Enough for today")).toBeInTheDocument();
    unmount();
    const me = await fieldVerdict.me();
    vi.spyOn(fieldVerdict, "me").mockResolvedValue({ ...me, verified_fields: [], fields: [] });
    render(<FieldVerdict start={null} />);
    expect(await screen.findByText("Judging is for practitioners")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add your papers" })).toHaveAttribute("href", "/settings/papers");
  });
});

describe("rankings", () => {
  it("is a table with every number written out and honest places", async () => {
    render(<FieldVerdict start="rankings" />);
    const table = await screen.findByRole("table", { name: "Ranking in Ecology" });
    const row = within(table).getByRole("row", { name: /Northwind Large/ });
    expect(row).toHaveTextContent("1 to 2");
    expect(row).toHaveTextContent("1112 (1071 to 1158)");
    expect(screen.getByText(/Not ranked yet, too few votes: Lab Model Mini/)).toBeInTheDocument();
  });
  it("says how many judges are missing", async () => {
    const b = await fieldVerdict.board("statistics");
    vi.spyOn(fieldVerdict, "board").mockResolvedValue(b);
    render(<FieldVerdict start="rankings" />);
    expect(await screen.findByText(/needs 30 judges.*11 so far/)).toBeInTheDocument();
  });
});

describe("my questions and ties", () => {
  it("adds a question to a field from a list, and asks before deleting", async () => {
    const add = vi.spyOn(fieldVerdict, "addQuestion"), erase = vi.spyOn(fieldVerdict, "erase");
    const user = userEvent.setup();
    render(<FieldVerdict start="questions" />);
    expect(await screen.findByText(/Two judges said it is unclear/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add a question" }));
    await user.type(await screen.findByLabelText("Your question"), "Is it so?");
    await user.click(screen.getByRole("button", { name: "Add question" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith({ field: "ecology", text: "Is it so?", is_gold: false, decoy: "" }));
    expect(await screen.findByText("Is it so?")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Delete" })[0]!);
    expect(erase).not.toHaveBeenCalled();
    await user.click(within(screen.getByRole("group", { name: /for good/ })).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByText("Is it so?")).toBeNull());
  });
  it("declares a tie from the list of makers and says how long an ended one applies", async () => {
    const user = userEvent.setup();
    render(<FieldVerdict start="conflicts" />);
    await user.click(await screen.findByRole("button", { name: "I have a tie to this maker" }));
    const ties = await screen.findByRole("list", { name: "Your ties to makers" });
    expect(ties).toHaveTextContent("Harbour AI");
    await user.click(within(ties).getByRole("button", { name: "This has ended" }));
    await user.click(within(ties).getByRole("button", { name: "It has ended" }));
    expect(await screen.findByText(/still not shown its models until/)).toBeInTheDocument();
  });
});

it.each(["judge", "rankings", "questions", "conflicts"])("%s has no accessibility errors", async (tab) => {
  const { container } = render(<FieldVerdict start={tab} />);
  await waitFor(() => expect(container.querySelector(".sk, .skeleton, [aria-busy=true]")).toBeNull());
  await waitFor(() => expect(screen.getByRole("tabpanel").textContent).toMatch(/\w{4}/));
  const out = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
  expect(out.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
});
