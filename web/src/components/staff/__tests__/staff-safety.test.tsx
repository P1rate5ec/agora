// Emergency freeze and kept evidence, staff side: nothing happens without a reason, limits are said in words, content
// is shown only after it was opened, and a held picture never.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FreezeAccount } from "../FreezeAccount";
import { EvidenceHeld } from "../EvidenceHeld";
import { staffSafety } from "@/lib/api/staffSafety";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFreeze } from "@/lib/api/mock/staffsafety";
import { devSession, resetSessionStoreForTests, setSession } from "@/lib/auth/session";

const WHY = "Threatening several members";
beforeEach(() => { setMockMode(true); resetMock(); resetSessionStoreForTests(); setSession(devSession("u_ada:admin")); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

describe("FreezeAccount", () => {
  it("asks for a reason the member will read, then freezes", async () => {
    const freeze = vi.spyOn(staffSafety, "freeze");
    render(<FreezeAccount userId="u_lin" />);
    await userEvent.click(await screen.findByRole("button", { name: "Freeze account" }));
    const sheet = screen.getByRole("dialog");
    expect(sheet).toHaveTextContent("for 72 hours");
    await userEvent.click(within(sheet).getByRole("button", { name: "Freeze it" }));
    expect(freeze).not.toHaveBeenCalled();
    expect(within(sheet).getByRole("alert")).toHaveTextContent("at least 10 characters");
    await userEvent.type(within(sheet).getByLabelText("Reason (the member reads this)"), WHY);
    await userEvent.click(within(sheet).getByRole("button", { name: "Freeze it" }));
    expect(freeze).toHaveBeenCalledWith("u_lin", WHY);
    expect(await screen.findByText(/You can start 4 more today/)).toBeInTheDocument();
  });

  it.each([
    [{ allowed: false, who: "off" }, /switched off on this server/],
    [{ allowed: false, who: "admin" }, /Only an admin can start one/],
    [{ left_today: 0 }, /used all your freezes for today/],
  ])("cannot be started when the server says no: %j", async (status, words) => {
    setMockFreeze(status);
    render(<FreezeAccount userId="u_lin" />);
    expect(await screen.findByText(words)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Freeze account" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Lift freeze" })).toBeEnabled(); // lifting always works
  });
});

describe("EvidenceHeld", () => {
  it("shows no content until a copy is opened with a reason", async () => {
    const read = vi.spyOn(staffSafety, "readEvidence");
    render(<EvidenceHeld />);
    await screen.findByRole("list", { name: "Kept evidence" });
    expect(screen.queryByText("Example of a reported post")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Open evidence ev_1" }));
    await userEvent.type(screen.getByLabelText(/Reason/), "Police request, file 12");
    await userEvent.click(screen.getByRole("button", { name: "Open it" }));
    expect(read).toHaveBeenCalledWith("ev_1", "Police request, file 12", undefined);
    expect(await screen.findByText("Example of a reported post")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(screen.queryByText("Example of a reported post")).toBeNull();
  });

  it("describes a held picture and never renders one", async () => {
    vi.spyOn(staffSafety, "readEvidence").mockResolvedValue({ ...(await staffSafety.evidence())[0]!, trigger: "image_match",
      record: { report: { reason: "minor", details: "", reported_at: null }, account: null, item: {}, image: { type: "image/png", size: 4096, sha256: "a" } } });
    const { container } = render(<EvidenceHeld />);
    await userEvent.click(await screen.findByRole("button", { name: "Open evidence ev_1" }));
    await userEvent.type(screen.getByLabelText(/Reason/), "Incident procedure step 2");
    await userEvent.click(screen.getByRole("button", { name: "Open it" }));
    expect(await screen.findByText(/It is not shown here/)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  it("tells a moderator this is for admins", async () => {
    setSession(devSession("u_mod:moderator"));
    vi.spyOn(staffSafety, "evidence").mockRejectedValue(new ApiError(403, "admin only"));
    render(<EvidenceHeld />);
    expect(await screen.findByText("Admins only")).toBeInTheDocument();
  });
});
