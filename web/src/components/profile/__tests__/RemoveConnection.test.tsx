import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProfileActions } from "../ProfileActions";
import { requests } from "@/lib/api";
import { ApiError, setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/profile/x", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });

describe("ending a connection from a profile", () => {
  it("asks first, then removes it and offers Connect again", async () => {
    const id = mockDb().connections[0]!;
    const user = userEvent.setup();
    render(<ProfileActions userId={id} name="Lin" />);
    expect(await screen.findByText("Connected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "More for Lin" }));
    await user.click(await screen.findByRole("button", { name: "Remove connection" }));
    expect(screen.getByText(/They are not told/)).toBeInTheDocument();
    expect(mockDb().connections).toContain(id);
    await user.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(mockDb().connections).not.toContain(id));
    expect(await screen.findByRole("button", { name: "Connect" })).toBeInTheDocument();
  });
  it("says so when it fails, and is not offered for someone who is no connection", async () => {
    vi.spyOn(requests, "disconnect").mockRejectedValue(new ApiError(503, "Agora is not reachable right now."));
    const user = userEvent.setup();
    const { unmount } = render(<ProfileActions userId={mockDb().connections[0]!} name="Lin" />);
    await screen.findByText("Connected");
    await user.click(screen.getByRole("button", { name: "More for Lin" }));
    const sheet = await screen.findByRole("dialog");
    await user.click(within(sheet).getByRole("button", { name: "Remove connection" }));
    await user.click(within(sheet).getByRole("button", { name: "Remove" }));
    expect(await within(sheet).findByText(/not reachable/)).toBeInTheDocument();
    unmount();
    render(<ProfileActions userId="u_nobody" name="Kim" />);
    await user.click(await screen.findByRole("button", { name: "More for Kim" }));
    expect(screen.queryByRole("button", { name: "Remove connection" })).not.toBeInTheDocument();
  });
});
