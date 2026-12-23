// Staff waitlist page: counts, the audited export (CSV) and erasure on request.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { WaitlistStaff } from "../WaitlistStaff";
import { waitlistAdmin, waitlistCsv, type WaitlistExportRow } from "@/lib/api/waitlistAdmin";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

const ROW: WaitlistExportRow = { email: "a@example.org", field: "other", field_other: "=HYPERLINK(\"http://x\")", lang: "en", consent_version: "v1",
  consent_text: "I agree, \"really\"", consented_at: "2026-12-10T10:00:00+00:00", confirmed_at: null, unsubscribe_url: "https://app.example/u#token=t" };

describe("waitlistCsv", () => {
  it("quotes commas and quotes, and defuses spreadsheet formulas typed by strangers", () => {
    const [head, line] = waitlistCsv([ROW]).split("\r\n");
    expect(head).toBe("email,field,field_other,lang,consent_version,consent_text,consented_at,confirmed_at,unsubscribe_url");
    expect(line).toContain("\"'=HYPERLINK(\"\"http://x\"\")\"");
    expect(line).toContain("\"I agree, \"\"really\"\"\"");
    expect(line).toContain(",,https://app.example/u#token=t");
  });
});

describe("WaitlistStaff", () => {
  it("shows counts only: no address anywhere in the summary", async () => {
    render(<WaitlistStaff />);
    const totals = await screen.findByRole("list", { name: "Totals" });
    expect(within(totals).getByText("Confirmed").parentElement).toHaveTextContent("3");
    expect(screen.getByText(/E-mail is not being sent/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/@example\.org/);
    expect(within(screen.getByRole("list", { name: "Confirmed by field" })).queryByText("biology")).toBeNull();
  });

  it("needs a real reason before exporting, then downloads", async () => {
    const exp = vi.spyOn(waitlistAdmin, "exportConfirmed");
    const create = vi.fn(() => "blob:x");
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<WaitlistStaff />);
    await screen.findByRole("list", { name: "Totals" });
    await userEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(exp).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("at least 10 characters");
    await userEvent.type(document.getElementById("wl-exp-reason")!, "Launch day mailing");
    await userEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(exp).toHaveBeenCalledWith("Launch day mailing");
    expect(await screen.findByText(/1 confirmed address downloaded/)).toBeInTheDocument();
    expect(create).toHaveBeenCalled();
  });

  it("erases an address and says when there was nothing to erase", async () => {
    render(<WaitlistStaff />);
    await screen.findByRole("list", { name: "Totals" });
    await userEvent.type(screen.getByLabelText("E-mail address"), "nobody@example.org");
    await userEvent.type(document.getElementById("wl-erase-reason")!, "Asked by e-mail to be removed");
    await userEvent.click(screen.getByRole("button", { name: "Erase address" }));
    expect(await screen.findByText(/is not on the waitlist/)).toBeInTheDocument();
  });

  it("tells a moderator this page is for admins, without a status code", async () => {
    vi.spyOn(waitlistAdmin, "summary").mockRejectedValue(new ApiError(403, "admin role required"));
    render(<WaitlistStaff />);
    expect(await screen.findByText("Admins only")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/403/);
  });
});

describe("confirmation e-mails", () => {
  it("shows the limits, holds with a reason, and starts again", async () => {
    const spy = vi.spyOn(waitlistAdmin, "setHeld");
    render(<WaitlistStaff />);
    expect(within(await screen.findByRole("list", { name: "Sending" })).getByText("4 of 300")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Hold e-mails" }));
    const sheet = await screen.findByRole("dialog");
    await userEvent.type(within(sheet).getByRole("textbox"), "Someone feeds us lists");
    await userEvent.click(within(sheet).getByRole("button", { name: "Hold e-mails" }));
    expect(await screen.findByText(/Staff put them on hold/)).toBeInTheDocument();
    expect(spy).toHaveBeenCalledWith(true, "Someone feeds us lists");
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Start sending again" })).toBeInTheDocument();
  });
});
