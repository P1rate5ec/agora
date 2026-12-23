// Staff invites: preview before sending, one person, a hand-over link shown once, send again and withdraw.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axeViolations } from "@/test/axe";
import { InviteStaff } from "../InviteStaff";
import { invitesAdmin } from "@/lib/api/invitesAdmin";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });
const card = (name: string) => within(screen.getByRole("heading", { name }).closest("form, section") as HTMLElement);

describe("InviteStaff", () => {
  it("shows the state, places and counts, and shortened addresses only", async () => {
    const { container } = render(<InviteStaff />);
    expect(await screen.findByText(/41 people have joined, 9 of 50 places left/)).toBeInTheDocument();
    const totals = within(screen.getByRole("list", { name: "Invite totals" }));
    for (const [label, n] of [["Invited", "2"], ["Joined", "1"], ["Expired", "1"]]) expect(totals.getByText(label!).parentElement).toHaveTextContent(n!);
    expect(screen.getByText("ma…@example.org")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("previews a batch, warns about places, and sends only after the second button", async () => {
    const batch = vi.spyOn(invitesAdmin, "batch");
    render(<InviteStaff />);
    await screen.findByRole("list", { name: "Invite totals" });
    const f = card("Invite from the waitlist");
    await userEvent.click(f.getByRole("button", { name: "See who gets one" }));
    expect(f.getByRole("alert")).toHaveTextContent("at least 10 characters");
    await userEvent.type(f.getByLabelText(/Reason/), "first pilot group");
    await userEvent.click(f.getByRole("button", { name: "See who gets one" }));
    expect(await f.findByText(/more than the 9 places left/)).toBeInTheDocument();
    expect(batch).not.toHaveBeenCalled();
    await userEvent.clear(f.getByLabelText("How many people"));
    await userEvent.type(f.getByLabelText("How many people"), "4");
    expect(f.queryByRole("button", { name: /^Invite / })).toBeNull(); // a changed choice needs a new preview
    await userEvent.click(f.getByRole("button", { name: "See who gets one" }));
    await userEvent.click(await f.findByRole("button", { name: "Invite 4 people" }));
    expect(batch).toHaveBeenCalledWith(4, "", "first pilot group");
    expect(await screen.findByText(/4 people will get an invite e-mail/)).toBeInTheDocument();
  });

  it("invites one waitlist address, explains any other, and makes a link shown once", async () => {
    render(<InviteStaff />);
    await screen.findByRole("list", { name: "Invite totals" });
    const f = card("Invite one person");
    await userEvent.type(f.getByLabelText(/Reason/), "colleague from the talk");
    await userEvent.type(f.getByLabelText("Waitlist e-mail address"), "stranger@example.org");
    await userEvent.click(f.getByRole("button", { name: "E-mail an invite" }));
    expect(await f.findByRole("alert")).toHaveTextContent("Make an invite link instead");
    await userEvent.click(f.getByRole("button", { name: "Make a link instead" }));
    expect(((await f.findByLabelText(/Invite link/)) as HTMLInputElement).value).toContain("/invite#code=AGORA-");
  });

  it("sends again and withdraws after asking", async () => {
    const resend = vi.spyOn(invitesAdmin, "resend");
    const revoke = vi.spyOn(invitesAdmin, "revoke");
    render(<InviteStaff />);
    const row = within((await screen.findByText("li…@example.org")).closest("li")!);
    await userEvent.click(row.getByRole("button", { name: "Withdraw" }));
    await userEvent.click(row.getByRole("button", { name: "Yes, withdraw" }));
    expect(revoke).toHaveBeenCalledWith("iv_3");
    const old = within(screen.getByText("no…@example.org").closest("li")!);
    await userEvent.click(old.getByRole("button", { name: "Send again" }));
    await userEvent.click(old.getByRole("button", { name: "Yes, send" }));
    expect(resend).toHaveBeenCalledWith("iv_2");
  });

  it("shows why nothing goes out, the empty list and a failed load", async () => {
    const real = await invitesAdmin.overview();
    const spy = vi.spyOn(invitesAdmin, "overview").mockResolvedValueOnce({ ...real, items: [], held: "paused" });
    const { unmount } = render(<InviteStaff />);
    expect(await screen.findByText(/while new members are paused/)).toBeInTheDocument();
    expect(screen.getByText("Nobody is invited yet")).toBeInTheDocument();
    unmount();
    spy.mockRejectedValueOnce(new ApiError(500, "x"));
    render(<InviteStaff />);
    expect(await screen.findByText("Could not load the invites.")).toBeInTheDocument();
  });
});
