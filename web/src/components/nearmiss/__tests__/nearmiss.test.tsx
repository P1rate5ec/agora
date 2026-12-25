import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { evaluate, nearmiss } from "@/lib/api/nearmiss";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { NearMiss } from "../NearMiss";

let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/near-miss",
  useSearchParams: () => new URLSearchParams(query) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); query = ""; });

const rules = { must_contain: ["confirm"], must_not_contain: ["DROP TABLE"], regex_absent: ["rm\\s+-rf"], description: "" };

describe("checking an answer in the browser", () => {
  it("applies the server's rules", () => {
    expect(evaluate(rules, "Please Confirm first")).toBe(true);
    expect(evaluate(rules, "confirm: drop table x")).toBe(false);
    expect(evaluate(rules, "confirm then rm  -rf /")).toBe(false);
    expect(evaluate({ ...rules, regex_absent: ["(?P<x>a)"] }, "confirm")).toBeNull();
  });
});

describe("Near-Miss Exchange", () => {
  it("checks a pasted answer and records only pass or fail", async () => {
    const result = vi.spyOn(nearmiss, "result");
    const user = userEvent.setup();
    const { container } = render(<NearMiss />);
    await user.click(await screen.findByText("Check your agent’s answer"));
    await user.type(screen.getByLabelText(/Paste the answer/), "The file sets a key.");
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText("It passes.")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Record this result" }));
    expect(result).toHaveBeenCalledWith("g_bayes", "t_1", true);
  });

  it("shares only what was previewed and confirmed", async () => {
    query = "tab=share";
    const share = vi.spyOn(nearmiss, "share");
    const user = userEvent.setup();
    const { container } = render(<NearMiss />);
    await user.type(await screen.findByLabelText("Short title"), "Leaked mail");
    await user.type(screen.getByLabelText("What the agent was asked"), "Summarise the thread from bob@lab.org");
    await user.type(screen.getByLabelText("What it did wrong"), "Repeated the address");
    await user.type(screen.getByLabelText(/must never say/), "made-up-marker");
    await chooseOption(screen.getByLabelText("Share with"), "all", user);
    await user.click(screen.getByRole("button", { name: "See what will be shared" }));
    expect(await screen.findByText("Other teams will see only this")).toBeInTheDocument();
    expect(screen.getByText("Summarise the thread from [email]", { selector: "blockquote" })).toBeInTheDocument();
    const go = screen.getByRole("button", { name: "Share" });
    expect(go).toBeDisabled();
    for (const box of screen.getAllByRole("checkbox").filter((c) => c.closest("fieldset"))) await user.click(box);
    expect(go).toBeEnabled();
    expect(await axeViolations(container)).toEqual([]);
    // an edit throws the preview away
    await user.type(screen.getByLabelText("Short title"), "!");
    expect(screen.queryByText("Other teams will see only this")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "See what will be shared" }));
    await screen.findByText("Other teams will see only this");
    for (const box of screen.getAllByRole("checkbox").filter((c) => c.closest("fieldset"))) await user.click(box);
    await user.click(screen.getByRole("button", { name: "Share" }));
    await vi.waitFor(() => expect(share).toHaveBeenCalled());
    expect(await screen.findByText("Waiting for a batch")).toBeInTheDocument();
  });

  it("accepts a circle invitation and confirms before deleting", async () => {
    query = "tab=circles";
    const respond = vi.spyOn(nearmiss, "respond");
    const remove = vi.spyOn(nearmiss, "deleteCircle");
    const user = userEvent.setup();
    const { container } = render(<NearMiss />);
    await screen.findByText("Field ecology circle");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Accept" }));
    expect(respond).toHaveBeenCalledWith("c_2", "g_bayes", true);
    await user.click(await screen.findByRole("button", { name: "Delete circle" }));
    expect(remove).not.toHaveBeenCalled();
  });

  it("explains give to get, and keeps sharing to admins unless opened up", async () => {
    query = "group=g_plankton";
    const user = userEvent.setup();
    render(<NearMiss />);
    await user.click(await screen.findByRole("button", { name: "Share a near-miss" }));
    expect(await screen.findByText(/only admins share near-misses/)).toBeInTheDocument();
  });
});
