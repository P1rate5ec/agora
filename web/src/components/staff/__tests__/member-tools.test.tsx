// Staff member tools: each action is explicit, reasons are required where the server keeps one, errors are words.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemberTools } from "../MemberTools";
import { staffMember } from "@/lib/api/staffMember";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

async function open(id = "u_lin") {
  render(<MemberTools />);
  expect(screen.getByRole("button", { name: "Open tools" })).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Member id"), id);
  await userEvent.click(screen.getByRole("button", { name: "Open tools" }));
  return screen.getByRole("region", { name: `Tools for member ${id}` });
}

describe("MemberTools", () => {
  it("does nothing until an action is chosen, and a ban needs a reason and a confirmation", async () => {
    const ban = vi.spyOn(staffMember, "ban");
    const tools = await open();
    await userEvent.click(within(tools).getByRole("button", { name: "Propose or confirm ban" }));
    await userEvent.click(within(tools).getByRole("button", { name: "Ban" }));
    expect(ban).not.toHaveBeenCalled();
    expect(within(tools).getByRole("alert")).toHaveTextContent("Write a short reason first");
    await userEvent.type(within(tools).getByLabelText(/Reason/), "Threats in a group chat");
    await userEvent.click(within(tools).getByRole("button", { name: "Propose or confirm ban" }));
    await userEvent.click(within(tools).getByRole("button", { name: "Ban" }));
    expect(ban).toHaveBeenCalledWith("u_lin", "Threats in a group chat");
    expect(await within(tools).findByRole("status")).toHaveTextContent("A different staff member must confirm");
  });

  it("lists credits and reverses one with a reason", async () => {
    const rev = vi.spyOn(staffMember, "reverseCredit");
    const tools = await open();
    await userEvent.click(within(tools).getByRole("button", { name: "Show credits" }));
    const list = await within(tools).findByRole("list", { name: "Reputation credits" });
    await userEvent.type(within(tools).getByLabelText(/Reason/), "Vote ring");
    await userEvent.click(within(list).getByRole("button", { name: "Reverse credit cr_1" }));
    expect(rev).toHaveBeenCalledWith("cr_1", "Vote ring");
    expect(await within(tools).findByRole("status")).toHaveTextContent("The credit was reversed.");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
  });

  it("says in words when there is no photo, never a status code", async () => {
    vi.spyOn(staffMember, "removePhoto").mockRejectedValue(new ApiError(404, "no picture to remove"));
    const tools = await open();
    await userEvent.type(within(tools).getByLabelText(/Reason/), "Not a photo of them");
    await userEvent.click(within(tools).getByRole("button", { name: "Remove photo" }));
    await userEvent.click(within(tools).getByRole("button", { name: "Remove" }));
    const alert = await within(tools).findByRole("alert");
    expect(alert).toHaveTextContent("This member has no photo to remove.");
    expect(alert.textContent).not.toMatch(/404/);
  });
});
