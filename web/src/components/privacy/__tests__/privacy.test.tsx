import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";
import { privacy } from "@/lib/api/privacy";
import { PrivacyCheckup } from "../PrivacyCheckup";
import { DataControlsSection } from "../DataControls";

const signOut = vi.fn();
vi.mock("@/lib/auth/AuthProvider", () => ({ useAuth: () => ({ signOut }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/settings", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); signOut.mockReset(); });

describe("PrivacyCheckup: people search switch", () => {
  it("lets a member leave people search, and saves it", async () => {
    render(<PrivacyCheckup />);
    await userEvent.click(screen.getByRole("button", { name: /Run privacy checkup/ }));
    await screen.findByText("Step 1 of 5: Your profile");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    const sw = screen.getByLabelText("Show me in people search");
    expect(sw).toBeChecked();
    await userEvent.click(sw);
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect((await privacy.get()).appear_in_search).toBe(false);
  });

  it("leaves the switch out when the server does not offer it", async () => {
    vi.spyOn(privacy, "get").mockResolvedValue({ discoverable_by_email: false, search_engine_indexing: false, show_online_status: true, read_receipts: true });
    render(<PrivacyCheckup />);
    await userEvent.click(screen.getByRole("button", { name: /Run privacy checkup/ }));
    await screen.findByText("Step 1 of 5: Your profile");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByLabelText("Let search engines show my public profile")).toBeInTheDocument();
    expect(screen.queryByLabelText("Show me in people search")).toBeNull();
    vi.restoreAllMocks();
  });
});

describe("PrivacyCheckup", () => {
  it("is one row that opens five steps in a sheet, with links and saved toggles", async () => {
    render(<PrivacyCheckup />);
    await userEvent.click(screen.getByRole("button", { name: /Run privacy checkup/ }));
    expect(screen.getByRole("dialog", { name: "Privacy checkup" })).toBeInTheDocument();
    expect(await screen.findByText("Step 1 of 5: Your profile")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review who sees each field" })).toHaveAttribute("href", "/settings/privacy#privacy");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    const email = screen.getByLabelText("Let people who know my e-mail address find me");
    expect(email).not.toBeChecked();
    expect(screen.getByLabelText("Let search engines show my public profile")).not.toBeChecked();
    await userEvent.click(email);
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect((await privacy.get()).discoverable_by_email).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    const receipts = screen.getByLabelText("Send read receipts");
    expect(receipts).toBeChecked();
    await userEvent.click(receipts);
    expect((await privacy.get()).read_receipts).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("link", { name: "Review AI settings" })).toHaveAttribute("href", "/settings/feed#ai");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("link", { name: "Review security" })).toHaveAttribute("href", "/settings/account#security");
    await userEvent.click(screen.getByRole("button", { name: "Finish" }));
    expect(screen.getByText(/Checkup done/)).toBeInTheDocument();
  });
});

describe("DataControlsSection", () => {
  it("is the data card and downloads the export", async () => {
    const create = vi.fn(() => "blob:x");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() }));
    const { container } = render(<DataControlsSection />);
    expect(container.querySelector("section#data.card")).not.toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Download my data" }));
    expect(await screen.findByText(/Your data is downloaded/)).toBeInTheDocument();
    expect(create).toHaveBeenCalled();
  });

  it("deleting is one row that opens a staged flow: choose, then confirm; nothing happens before the confirm", async () => {
    render(<DataControlsSection />);
    expect(screen.queryByRole("button", { name: "Delete my account now" })).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: /Delete your account/ }));
    const sheet = screen.getByRole("dialog", { name: "Delete your account" });
    await userEvent.click(within(sheet).getByRole("button", { name: /Delete now/ }));
    const now = screen.getByRole("button", { name: "Delete my account now" });
    expect(now).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/type DELETE to confirm/), "DELET");
    expect(now).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    await userEvent.click(screen.getByRole("button", { name: /Delete in 30 days/ }));
    expect(mockDb().me.status).toBe("active");
    expect(signOut).not.toHaveBeenCalled();
  });

  it("schedules deletion with a grace period, then the banner cancels it", async () => {
    render(<DataControlsSection />);
    await userEvent.click(await screen.findByRole("button", { name: /Delete your account/ }));
    await userEvent.click(screen.getByRole("button", { name: /Delete in 30 days/ }));
    await userEvent.click(screen.getByRole("button", { name: "Delete my account in 30 days" }));
    expect(await screen.findByText(/will be deleted on/)).toBeInTheDocument();
    expect(signOut).toHaveBeenCalled();
    expect(mockDb().me.status).toBe("deactivated");
    await userEvent.click(screen.getByRole("button", { name: "Keep my account" }));
    expect(await screen.findByText("Deletion cancelled. Welcome back.")).toBeInTheDocument();
    expect(mockDb().me.status).toBe("active");
  });

  it("deactivates with an in-place confirm and deletes now only after typing DELETE", async () => {
    render(<DataControlsSection />);
    await userEvent.click(await screen.findByRole("button", { name: "Deactivate my account" }));
    await userEvent.click(screen.getByRole("button", { name: "Deactivate" }));
    expect(mockDb().me.status).toBe("deactivated");
    expect(signOut).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: /Delete your account/ }));
    await userEvent.click(screen.getByRole("button", { name: /Delete now/ }));
    const now = screen.getByRole("button", { name: "Delete my account now" });
    expect(now).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/type DELETE to confirm/), "DELETE");
    await userEvent.click(now);
    expect(mockDb().me.status).toBe("deleted");
  });
});
