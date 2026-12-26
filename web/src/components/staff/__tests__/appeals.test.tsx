// Staff side of appeals, the moderation log and lifting a ban: routes that had no screen before.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Appeals } from "../Appeals";
import { ModerationLog } from "../ModerationLog";
import { moderation } from "@/lib/api/moderation";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

describe("staff appeals", () => {
  it("needs a reason, then reverses the decision and drops the appeal from the list", async () => {
    const decide = vi.spyOn(moderation, "decideAppeal");
    render(<Appeals />);
    const list = await screen.findByRole("list", { name: "Open appeals" });
    expect(within(list).getByText(/quote from the paper/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reverse the decision" }));
    await userEvent.click(screen.getByRole("button", { name: "Reverse it" }));
    expect(decide).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Fill in: reason for your decision");
    await userEvent.type(screen.getByLabelText(/Reason for your decision/), "It was a quotation.");
    await userEvent.click(screen.getByRole("button", { name: "Reverse it" }));
    expect(decide).toHaveBeenCalledWith("ap_1", true, "It was a quotation.");
    expect(await screen.findByText("No open appeals")).toBeInTheDocument();
  });

  it("says in plain words when the same moderator may not decide", async () => {
    vi.spyOn(moderation, "decideAppeal").mockRejectedValue(new ApiError(403, "another moderator must decide an appeal against your own action"));
    render(<Appeals />);
    await userEvent.click(await screen.findByRole("button", { name: "Keep the decision" }));
    await userEvent.type(screen.getByLabelText(/Reason for your decision/), "Stands.");
    await userEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Another moderator must decide this one");
    expect(screen.getByRole("list", { name: "Open appeals" })).toBeInTheDocument();
  });

  it("does not offer a decision the same person may not take", async () => {
    vi.spyOn(moderation, "appeals").mockResolvedValue([{ id: "ap_2", action_id: "a", user_id: "u_x", text: "Please look again.", status: "open", decision_note: "", action: "suspend", needs_other: true }]);
    render(<Appeals />);
    expect(await screen.findByText(/Somebody else has to decide this one/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Keep the decision" })).toBeNull();
  });

  it("offers a retry when appeals cannot be loaded", async () => {
    vi.spyOn(moderation, "appeals").mockRejectedValue(new Error("x"));
    render(<Appeals />);
    expect(await screen.findByText("Could not load appeals.")).toBeInTheDocument();
  });
});

describe("moderation log and lifting a ban", () => {
  it("lists log entries newest first", async () => {
    render(<ModerationLog />);
    const list = await screen.findByRole("list", { name: "Moderation log" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("report.resolve");
    expect(screen.queryByRole("button", { name: "Show older entries" })).toBeNull();
  });

  it("explains the two-person rule when a ban lift is only proposed", async () => {
    const unban = vi.spyOn(moderation, "unban");
    render(<ModerationLog />);
    await userEvent.click(screen.getByRole("button", { name: "Propose or confirm" }));
    expect(unban).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Paste the member id");
    await userEvent.type(screen.getByLabelText("Member id"), "u_lin");
    await userEvent.click(screen.getByRole("button", { name: "Propose or confirm" }));
    expect(unban).toHaveBeenCalledWith("u_lin");
    expect(await screen.findByRole("status")).toHaveTextContent("A different moderator (or an admin) must confirm");
  });

  it("turns a 409 into words, never a status code", async () => {
    vi.spyOn(moderation, "unban").mockRejectedValue(new ApiError(409, "user is not banned"));
    render(<ModerationLog />);
    await userEvent.type(screen.getByLabelText("Member id"), "u_ok");
    await userEvent.click(screen.getByRole("button", { name: "Propose or confirm" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This account is not banned");
    expect(alert.textContent).not.toMatch(/409/);
  });
});
