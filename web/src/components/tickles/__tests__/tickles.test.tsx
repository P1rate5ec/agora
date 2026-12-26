import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { tickles } from "@/lib/api/tickles";
import { TickleDetail } from "../TickleDetail";
import { TickleList } from "../TickleList";
import { lineOf } from "../Canon";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/tickles" }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => setMockMode(null));

const click = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));

describe("Tickles", () => {
  it("lists tickles", async () => {
    render(<TickleList />);
    expect(await screen.findByRole("link", { name: "Could we mine asteroids by 2060?" })).toBeInTheDocument();
  });

  it("votes a proposal into the canon, then branches from an entry", async () => {
    render(<TickleDetail id="tk_1" />);
    await click("Vote yes");
    expect(await screen.findByText(/Nothing is waiting for votes/)).toBeInTheDocument();
    expect(screen.getByText("Ore refining happens in orbit, not on Earth.")).toBeInTheDocument();
    await click("More for entry 1");
    await click("Branch from here");
    await userEvent.type(screen.getByLabelText("Branch name (optional)"), "Lunar base");
    await userEvent.type(screen.getByLabelText("Your words"), "The ore goes to the Moon.");
    await click("Propose");
    expect(await screen.findByText(/New branch after entry 1: Lunar base/)).toBeInTheDocument();
    await click("Vote yes");
  });

  it("rates the reality meter, cites a safe link and weighs one", async () => {
    render(<TickleDetail id="tk_1" />);
    await click("Holds up");
    expect(await screen.findByText(/2 say it holds up/)).toBeInTheDocument();
    await click("Submit my rating");
    expect(await screen.findByText(/2 ratings/)).toBeInTheDocument();
    const form = screen.getByRole("form", { name: "Cite a link" });
    await userEvent.type(within(form).getByLabelText("Web address"), "https://example.org/b");
    await userEvent.type(within(form).getByLabelText("What it shows"), "Costs are still high");
    await userEvent.click(within(form).getByLabelText("Against"));
    await userEvent.click(within(form).getByRole("button", { name: "Add link", hidden: true }));
    expect(await screen.findByRole("link", { name: "Costs are still high" })).toHaveAttribute("rel", "noopener noreferrer nofollow");
  });

  it("loads a long canon page by page and votes on the words that were shown", async () => {
    const t = await tickles.get("tk_1");
    const entry = (n: number) => ({ ...t.canon![0]!, id: `c${n}`, position: n, text: `Entry number ${n}` });
    vi.spyOn(tickles, "get").mockResolvedValue({ ...t, canon: [entry(1), entry(2)], canon_total: 3, canon_next: 2 });
    const page = vi.spyOn(tickles, "canon").mockResolvedValue({ items: [entry(3)], total: 3, next_after: null });
    const vote = vi.spyOn(tickles, "vote").mockRejectedValue(new Error("the words of this proposal changed; read it again before you vote"));
    render(<TickleDetail id="tk_1" />);
    expect(await screen.findByText("2 of 3 entries shown")).toBeInTheDocument();
    await click("Show more entries");
    expect(await screen.findByText("Entry number 3")).toBeInTheDocument();
    expect(page).toHaveBeenCalledWith("tk_1", 2);
    expect(screen.queryByRole("button", { name: "Show more entries" })).toBeNull();
    await click("Vote yes");
    expect(vote).toHaveBeenCalledWith("pp_1", "yes", expect.stringMatching(/./));
    expect(await screen.findByRole("alert")).toHaveTextContent("read it again");
    vi.restoreAllMocks();
  });

  it("builds a branch's line from the trunk up to the fork", () => {
    const e = (id: string, position: number, branch_id: string | null) => ({ id, position, branch_id }) as never;
    const t = { canon: [e("a", 1, null), e("b", 2, null), e("c", 3, "x")], branches: [{ id: "x", name: "X", from_canon_id: "a" }] };
    expect(lineOf(t, "x").map((c) => c.id)).toEqual(["a", "c"]);
    expect(lineOf(t, null).map((c) => c.id)).toEqual(["a", "b"]);
  });
});
