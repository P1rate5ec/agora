import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Governance } from "../governance/Governance";
import { DeadEnds } from "../deadends/DeadEnds";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { devSession, setSession } from "@/lib/auth/session";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/governance", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); setSession(devSession("u_ada")); });
const card = async (title: string | RegExp) => within((await screen.findByRole("heading", { name: title })).closest("li")!);

describe("Governance", () => {
  it("asks which group first", async () => {
    render(<Governance />);
    expect(await screen.findByText("Every group has its own votes and rules.")).toBeInTheDocument();
    // A mediator is never in the group they help, so their case shows without choosing one.
    expect((await card(/Field data from 2024/)).getByText("Your turn")).toBeInTheDocument();
  });
  it("shows whose vote is needed, takes the vote and then stops asking", async () => {
    const user = userEvent.setup();
    render(<Governance group="g_bayes" />);
    const title = /hierarchical models book/;
    expect((await card(title)).getByText("Your vote is needed")).toBeInTheDocument();
    await user.click((await card(title)).getByRole("button", { name: "Vote yes" }));
    expect(await screen.findByText(/You voted yes/)).toBeInTheDocument();
    expect((await card(title)).queryByRole("button", { name: "Vote yes" })).toBeNull();
  });
  it("starts a vote from a plain question", async () => {
    const user = userEvent.setup();
    render(<Governance group="g_bayes" />);
    await user.click(await screen.findByRole("button", { name: "New proposal" }));
    const form = within(await screen.findByRole("form", { name: "New proposal" }));
    await user.type(form.getByLabelText("Your question, answered with yes or no"), "Buy a microscope?");
    await user.click(form.getByRole("button", { name: "Start the vote" }));
    expect(await screen.findByRole("heading", { name: "Buy a microscope?" })).toBeInTheDocument();
  });
  it("a party can accept, and a mediator can write a proposal", async () => {
    const user = userEvent.setup();
    render(<Governance group="g_bayes" />);
    await user.click(await screen.findByRole("tab", { name: /Disputes/ }));
    const mine = await card(/The bloom timing paper/);
    expect(mine.getByText("Your turn")).toBeInTheDocument();
    await user.click(mine.getByRole("button", { name: "Accept" }));
    expect(await (await card(/The bloom timing paper/)).findByRole("heading", { name: /Waiting for the others|Settled/ })).toBeInTheDocument();
    const theirs = await card(/Field data from 2024/);
    await user.type(theirs.getByLabelText("Your proposal"), "Count them, and say so in the methods.");
    await user.click(theirs.getByRole("button", { name: "Send the proposal" }));
    expect(await screen.findByText("Count them, and say so in the methods.")).toBeInTheDocument();
  });
});

describe("governance alerts", () => {
  it("open the vote's group, or the disputes", () => {
    const n = (kind: string, data: Record<string, unknown>) => notificationLink({ id: "n", kind, title: "", body: "", data } as unknown as Notification);
    expect(n("governance.vote_opened", { proposal_id: "p", group_id: "g 1" })).toBe("/governance?group=g%201");
    expect(n("governance.mediation_assigned", { dispute_id: "d" })).toBe("/governance?tab=disputes");
  });
});

describe("Dead ends", () => {
  it("finds what others wrote, and saves one for connections only unless you say otherwise", async () => {
    const user = userEvent.setup();
    render(<DeadEnds />);
    await user.type(screen.getByRole("searchbox", { name: "Search dead ends" }), "clay");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByRole("heading", { name: "Dye tracing in clay soil" })).toBeInTheDocument();
    await vi.waitFor(() => expect(screen.queryByRole("heading", { name: /Coarse grids/ })).toBeNull());
    await user.click(screen.getByRole("button", { name: "Write one down" }));
    const form = within(await screen.findByRole("form", { name: "Record a dead end" }));
    await user.type(form.getByLabelText("In one line"), "Clay eats the tracer");
    await user.click(form.getByRole("button", { name: "Save" }));
    const row = await card("Clay eats the tracer");
    expect(row.getByText("Your connections can see it")).toBeInTheDocument();
  });
});
