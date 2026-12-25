import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { favorApi } from "./api";
import { FavorLoops } from "./FavorLoops";

let query = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/favor-loops", useSearchParams: () => new URLSearchParams(query),
}));
beforeEach(() => { vi.restoreAllMocks(); query = ""; setMockMode(true); resetMock(); });

const card = async (label: string) => (await screen.findByText(label, { selector: ".tag-status" })).closest("article")!;

describe("Favor Loops: loops", () => {
  it("draws who does what for whom without naming strangers", async () => {
    const { container } = render(<FavorLoops />);
    const proposed = await card("Your answer is needed");
    const steps = within(within(proposed).getByRole("list", { name: "Who does what for whom" })).getAllByRole("listitem");
    expect(steps.map((s) => s.querySelector("strong")!.textContent)).toEqual([
      "You help Person A: Check my analysis script", "Person A helps Person B", "Person B helps you: Proofread a chapter",
    ]);
    expect(within(proposed).getByText(/Help goes round in a circle of 3/)).toBeInTheDocument();
    expect(within(proposed).getByText(/Names are shown only once everyone accepts/)).toBeInTheDocument();
    expect(within(proposed).queryByRole("link")).toBeNull();
    expect(container.textContent).not.toMatch(/lg_1|fl_1/);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("accepts, and asks before declining", async () => {
    const respond = vi.spyOn(favorApi, "respond");
    const user = userEvent.setup();
    render(<FavorLoops />);
    await user.click(within(await card("Your answer is needed")).getByRole("button", { name: "Accept" }));
    const waiting = await card("Waiting for the others");
    expect(respond).toHaveBeenLastCalledWith("fl_1", true);
    await user.click(within(waiting).getByRole("button", { name: "Take back and decline" }));
    expect(respond).toHaveBeenCalledTimes(1);
    await user.click(within(waiting).getByRole("button", { name: "Yes, decline" }));
    expect(await card("Not taken up")).toBeInTheDocument();
    expect(respond).toHaveBeenLastCalledWith("fl_1", false);
  });

  it("confirms a favour only with a real note, and keeps notes to each other", async () => {
    const confirm = vi.spyOn(favorApi, "confirm");
    const user = userEvent.setup();
    render(<FavorLoops />);
    const on = await card("On");
    const button = within(on).getByRole("button", { name: "Confirm I got this help" });
    await user.type(within(on).getByLabelText("What was the help, and what did it unblock?"), "thanks");
    expect(button).toBeDisabled();
    await user.type(within(on).getByLabelText("What was the help, and what did it unblock?"), ", the abstract now says what we found and I could submit it");
    await user.click(button);
    await within(on).findByText("Confirmed");
    expect(confirm).toHaveBeenCalledWith("lg_5", "done", expect.stringContaining("thanks"));
    expect(within(on).getByText(/Your thank-you was sent/)).toBeInTheDocument();
    expect(within(on).getByRole("link", { name: "See your thank-yous" })).toHaveAttribute("href", "/assists");

    expect(await within(on).findByText("Thursday after lunch works for me.")).toBeInTheDocument();
    await user.type(within(on).getByLabelText("Write a note"), "See you then");
    await user.click(within(on).getByRole("button", { name: "Send note" }));
    expect(await within(on).findByText("See you then")).toBeInTheDocument();
  });

  it("steps out only after a second press", async () => {
    const leave = vi.spyOn(favorApi, "leave");
    const user = userEvent.setup();
    render(<FavorLoops />);
    const on = await card("On");
    await user.click(within(on).getByRole("button", { name: "Step out of this loop" }));
    expect(leave).not.toHaveBeenCalled();
    await user.click(within(on).getByRole("button", { name: "Yes, step out" }));
    expect(await card("Cancelled")).toBeInTheDocument();
  });

  it("does not invite notes on a loop that is over and has none", async () => {
    vi.spyOn(favorApi, "notes").mockResolvedValue([]);
    const loops = await favorApi.loops(20);
    const on = loops.find((l) => l.status === "active")!;
    vi.spyOn(favorApi, "loops").mockResolvedValue([{ ...on, status: "completed", can_message: false, can_leave: false }]);
    render(<FavorLoops />);
    const done = await card("Finished");
    await waitFor(() => expect(within(done).queryByText("Notes to each other")).toBeNull());
  });

  it("says what went wrong", async () => {
    vi.spyOn(favorApi, "respond").mockRejectedValue(new ApiError(409, "this loop is no longer open for answers"));
    const user = userEvent.setup();
    render(<FavorLoops />);
    await user.click(within(await card("Your answer is needed")).getByRole("button", { name: "Accept" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer open");
  });

  it("offers a retry when loading fails and a way forward when there is nothing", async () => {
    vi.spyOn(favorApi, "loops").mockRejectedValueOnce(new ApiError(500, "Server error")).mockResolvedValue([]);
    const user = userEvent.setup();
    render(<FavorLoops />);
    await user.click(within(await screen.findByRole("alert")).getByRole("button", { name: "Try again" }));
    await user.click(await screen.findByRole("button", { name: "My offers and needs" }));
    expect(await screen.findByRole("button", { name: "Add an offer or need" })).toBeInTheDocument();
  });
});

describe("Favor Loops: offers and needs", () => {
  const open = async (user: ReturnType<typeof userEvent.setup>) => {
    render(<FavorLoops />);
    await user.click(screen.getByRole("tab", { name: /My offers and needs/ }));
    await screen.findByRole("region", { name: "I can offer" });
  };

  it("adds a need with form fields only", async () => {
    const add = vi.spyOn(favorApi, "add");
    const user = userEvent.setup();
    await open(user);
    await user.click(screen.getByRole("button", { name: "Add an offer or need" }));
    const form = screen.getByRole("form", { name: "New listing" });
    await user.click(within(form).getByRole("radio", { name: "I need" }));
    await chooseOption(within(form).getByLabelText("Kind of help"), "compute", user);
    await user.click(within(form).getByRole("button", { name: "Add listing" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("short title");
    await user.type(within(form).getByLabelText("Title"), "GPU time for a small model");
    await user.type(within(form).getByLabelText(/Keywords/), "gpu, training");
    expect(await axeViolations(document.body)).toEqual([]);
    await user.click(within(form).getByRole("button", { name: "Add listing" }));
    expect(await within(screen.getByRole("region", { name: "I need" })).findByText("GPU time for a small model")).toBeInTheDocument();
    expect(add).toHaveBeenCalledWith(expect.objectContaining({ kind: "need", category: "compute", tags: ["gpu", "training"], hours: 1 }));
  });

  it("edits, pauses, resumes and removes; a listing in a loop is locked", async () => {
    const user = userEvent.setup();
    await open(user);
    const row = (title: string) => screen.getByRole("heading", { name: title }).closest("li")!;
    const locked = row("Review your statistics code");
    expect(within(locked).queryByRole("button", { name: /Remove|Edit/ })).toBeNull();
    const title = "An hour of help with plotting in R";
    await user.click(within(row(title)).getByRole("button", { name: `Pause: ${title}` }));
    await user.click(await within(row(title)).findByRole("button", { name: `Resume: ${title}` }));
    await user.click(await within(row(title)).findByRole("button", { name: `Edit: ${title}` }));
    const form = screen.getByRole("form", { name: "Edit listing" });
    await user.clear(within(form).getByLabelText("Title"));
    await user.type(within(form).getByLabelText("Title"), "Plotting help");
    await user.click(within(form).getByRole("button", { name: "Save changes" }));
    await screen.findByRole("heading", { name: "Plotting help" });
    await user.click(within(row("Plotting help")).getByRole("button", { name: "Remove" }));
    await user.click(within(row("Plotting help")).getByRole("button", { name: "Yes, remove" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Plotting help" })).toBeNull());
  });
});
