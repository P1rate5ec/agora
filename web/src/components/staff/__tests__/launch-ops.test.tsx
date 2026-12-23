// The staff "Launch" page: ranges as text, health with a way to act, the export, and its empty and refused states.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { clearQueryCache } from "@/lib/queryCache";
import { devSession, resetSessionStoreForTests, setSession } from "@/lib/auth/session";
import { launch } from "@/lib/api/launch";
import * as files from "@/lib/browserCrypto";
import { chooseOption } from "@/test/select";
import { axeViolations } from "@/test/axe";
import { LaunchOps } from "../ops/LaunchOps";

beforeEach(() => { setMockMode(true); resetMock(); clearQueryCache(); resetSessionStoreForTests(); setSession(devSession("u_ada:admin")); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });
const user = userEvent.setup();
const panel = (name: string) => screen.findByRole("region", { name });

describe("Launch", () => {
  it("shows every step as text in a table, with what it is out of", async () => {
    const { container } = render(<LaunchOps admin />);
    const box = await panel("How far people get");
    const row = await within(box).findByRole("row", { name: /Joined/ });
    expect(within(row).getByRole("cell", { name: "40 to 44" })).toBeInTheDocument();
    expect(within(box).getByRole("row", { name: /Came back in week 2/ })).toHaveTextContent("of 20 to 24 whose week is over");
    expect(within(box).getByRole("row", { name: /Came back in week 2/ })).toHaveTextContent("fewer than 5");
    expect(box).toHaveTextContent("waited 2 days or less after joining");
    expect(box).toHaveTextContent("Chat is not counted");
    for (const bar of container.querySelectorAll(".lp-bar")) expect(bar).toHaveAttribute("aria-hidden", "true");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows one step by day, and invite weeks that are too early", async () => {
    render(<LaunchOps admin />);
    const days = await panel("Day by day");
    expect(await within(days).findAllByRole("row")).toHaveLength(29);
    await chooseOption(within(days).getByRole("combobox"), "confirmed");
    expect(within(days).getByRole("table", { name: "Confirmed on the waitlist, by day" })).toHaveTextContent("20 to 24");
    const weeks = await panel("By invite week");
    expect(within(weeks).getAllByText("too early").length).toBeGreaterThan(0);
    expect(within(weeks).getByRole("region", { name: /scrolls sideways/ })).toHaveAttribute("tabindex", "0");
  });

  it("lists only what is wrong, and sends a moderator to an admin where they cannot act", async () => {
    render(<LaunchOps admin={false} />);
    const list = await screen.findByRole("list", { name: "Service health" });
    expect(list).toHaveTextContent("2 accounts could not be set up");
    expect(list).not.toHaveTextContent(/appeal/);
    expect(within(list).getByRole("link", { name: "Accounts" })).toHaveAttribute("href", "/operations?tab=accounts");
    expect(within(list).queryByRole("link", { name: "Delivery" })).toBeNull();
    expect(within(list).getAllByText("for an admin").length).toBe(2);
  });

  it("says so when all is well, before the first count, and when the role is missing", async () => {
    vi.spyOn(launch, "health").mockResolvedValue({ checked_at: new Date().toISOString(), mail_relay: "none", crash_days: 7, items: [] });
    vi.spyOn(launch, "figures").mockResolvedValue({ last_day: null, counted_at: null, return_days: 90, steps: [], median_hours: null, days: [], cohorts: [] });
    const { unmount } = render(<LaunchOps admin />);
    expect(await screen.findByText(/Nothing is failing/)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("No mail server is set");
    expect(await within(await panel("How far people get")).findByText(/within an hour/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /CSV/ })).toBeNull();
    unmount();
    clearQueryCache();
    resetSessionStoreForTests();
    setSession(devSession("u_ada"));
    vi.spyOn(launch, "figures").mockRejectedValue(new ApiError(403, "moderators only"));
    vi.spyOn(launch, "health").mockRejectedValue(new ApiError(503, "down"));
    render(<LaunchOps admin={false} />);
    expect(await within(await panel("Day by day")).findByText("Staff only")).toBeInTheDocument();
    expect(await within(await panel("Service health")).findByText(/Could not load/)).toBeInTheDocument();
  });

  it("downloads the CSV and explains a refusal", async () => {
    const save = vi.spyOn(files, "download").mockImplementation(() => undefined);
    render(<LaunchOps admin />);
    await user.click(await screen.findByRole("button", { name: "Download as CSV" }));
    expect(save).toHaveBeenCalledWith(expect.any(Blob), "agora-launch.csv");
    vi.spyOn(launch, "exportFile").mockRejectedValue(new ApiError(503, "exports are paused"));
    await user.click(screen.getByRole("button", { name: "Download as CSV" }));
    expect(await screen.findByText("Exports are paused")).toBeInTheDocument();
  });
});
