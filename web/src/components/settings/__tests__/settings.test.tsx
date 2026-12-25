import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { notifications } from "@/lib/api";
import { clearToasts, Toaster } from "@/components/kit";
import { legacyTarget, SECTIONS } from "../sections";
import { SettingsIndex, SettingsNav } from "../SettingsNav";
import { NotifSection } from "../SettingsForms";

const nav = vi.hoisted(() => ({ replace: vi.fn(), pathname: "/settings/privacy", params: {} as Record<string, string> }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: nav.replace }), usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(), useParams: () => nav.params,
  notFound: () => { throw new Error("NEXT_NOT_FOUND"); },
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

beforeEach(() => { setMockMode(true); resetMock(); nav.replace.mockReset(); });
afterEach(() => { vi.restoreAllMocks(); clearToasts(); window.history.replaceState(null, "", "/"); });

describe("old settings links (M10)", () => {
  it("send every old anchor and the feed/security returns to the section that now holds them", () => {
    expect(legacyTarget("", "#security")).toBe("/settings/account#security");
    expect(legacyTarget("", "#ai-h")).toBe("/settings/feed#ai-h");
    expect(legacyTarget("", "#feed")).toBe("/settings/feed");
    expect(legacyTarget("", "#notifications")).toBe("/settings/notifications");
    expect(legacyTarget("", "#vault-recovery")).toBe("/settings/account#vault-recovery");
    expect(legacyTarget("", "#support-h")).toBe("/settings/help#support-h");
    expect(legacyTarget("", "#privacy")).toBe("/settings/privacy");
    expect(legacyTarget("", "#set-safety")).toBe("/settings/safety");
    expect(legacyTarget("?feed=linked", "")).toBe("/settings/account?feed=linked");
    expect(legacyTarget("?security=updated", "#security")).toBe("/settings/account?security=updated#security");
    expect(legacyTarget("", "")).toBeNull();
    expect(legacyTarget("", "#nothing-here")).toBeNull();
  });

  it("/settings forwards an old anchor, and on phones shows the index", async () => {
    window.history.replaceState(null, "", "/settings#ai-h");
    const { default: SettingsPage } = await import("@/app/(app)/settings/page");
    const { unmount } = render(<SettingsPage />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/settings/feed#ai-h"));
    unmount();
    window.history.replaceState(null, "", "/settings");
    nav.replace.mockReset();
    render(<SettingsPage />);
    expect(await screen.findByRole("link", { name: /Notifications/ })).toHaveAttribute("href", "/settings/notifications");
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("an unknown section is a 404", async () => {
    nav.params = { section: "nope" };
    const { default: Section } = await import("@/app/(app)/settings/[section]/page");
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(() => render(<Section />)).toThrow("NEXT_NOT_FOUND");
  });
});

describe("index and rail", () => {
  it("the index has one row per section with its summary", () => {
    render(<SettingsIndex />);
    const rows = screen.getAllByRole("link");
    expect(rows).toHaveLength(SECTIONS.length);
    expect(within(rows[0]!).getByText("Sign-in, security, connected feed")).toBeInTheDocument();
  });

  it("the rail marks the open section", () => {
    render(<SettingsNav />);
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Account" })).not.toHaveAttribute("aria-current");
  });
});

describe("notification kinds (M70)", () => {
  it("one row per kind with a summary; its sheet's switches apply at once", async () => {
    const prefs = await notifications.prefs();
    const set = vi.spyOn(notifications, "setPrefs");
    const user = userEvent.setup();
    render(<NotifSection initial={prefs} enabled={() => false} />);
    expect(screen.queryByText(/Deals:/)).toBeNull();
    const row = screen.getByRole("button", { name: /Connect requests/ });
    expect(row).toHaveTextContent("In app · Push");
    await user.click(row);
    const sheet = screen.getByRole("dialog", { name: "Connect requests" });
    await user.click(within(sheet).getByRole("switch", { name: "Push to your devices" }));
    await waitFor(() => expect(set).toHaveBeenCalled());
    expect(set.mock.calls[0]![0]!.kinds?.connect_request?.push).toBe(false);
    expect(row).toHaveTextContent(/^Connect requestsIn app›?$/);
  });

  it("has one row for every AI, trust and lab feature, only while that feature is on", async () => {
    const prefs = await notifications.prefs();
    const set = vi.spyOn(notifications, "setPrefs");
    const user = userEvent.setup();
    const { unmount } = render(<NotifSection initial={prefs} enabled={() => false} />);
    expect(screen.queryByRole("button", { name: /Secure messages|AI drafts|Outside Ear/ })).toBeNull();
    unmount();
    render(<NotifSection initial={prefs} enabled={(m) => m === "securemsg" || m === "agents"} />);
    expect(screen.queryByRole("button", { name: /Outside Ear/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: /AI drafts, briefs and study rooms/ }));
    expect(screen.getByRole("dialog")).not.toHaveTextContent("Outside the app");
    await user.click(within(screen.getByRole("dialog")).getByRole("switch", { name: "Push to your devices" }));
    await waitFor(() => expect(set).toHaveBeenCalled());
    expect(set.mock.calls[0]![0]!.kinds?.agents?.push).toBe(false);  // the server applies it to every agents.* kind
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: /Secure messages and devices/ }));
    expect(screen.getByRole("dialog")).toHaveTextContent("Outside the app, such as on a locked screen, this only ever says");
  });

  it("offers e-mail at once only for the kinds the API names, off by default, and saves it", async () => {
    const prefs = await notifications.prefs();
    const set = vi.spyOn(notifications, "setPrefs");
    const user = userEvent.setup();
    render(<NotifSection initial={prefs} enabled={() => false} />);
    await user.click(screen.getByRole("button", { name: /Interview invitations/ }));
    const sheet = screen.getByRole("dialog", { name: "Interview invitations" });
    const sw = within(sheet).getByRole("switch", { name: "E-mail at once" });
    expect(sw).not.toBeChecked();
    expect(sheet).toHaveTextContent("never message text");
    await user.click(sw);
    await waitFor(() => expect(set).toHaveBeenCalled());
    expect(set.mock.calls[0]![0]).toMatchObject({ kinds: { group_interview: { email: true } }, language: "en" });
    expect(screen.getByRole("button", { name: /Interview invitations/ })).toHaveTextContent("In app · Push · E-mail");
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: /New followers/ }));
    expect(within(screen.getByRole("dialog", { name: "New followers" })).queryByRole("switch", { name: "E-mail at once" })).toBeNull();
  });

  it("follows a server default of on, keeps a chosen language, and says when all e-mail was stopped", async () => {
    const prefs = await notifications.prefs();
    const set = vi.spyOn(notifications, "setPrefs");
    const user = userEvent.setup();
    render(<NotifSection initial={{ ...prefs, defaults: { ...prefs.defaults, email: true }, language: "fr", email_opt_out: true }} enabled={() => false} />);
    await user.click(screen.getByRole("button", { name: /Group invitations/ }));
    const sheet = screen.getByRole("dialog", { name: "Group invitations" });
    expect(sheet).toHaveTextContent("You stopped all e-mail");
    const sw = within(sheet).getByRole("switch", { name: "E-mail at once" });
    expect(sw).toBeChecked();
    await user.click(sw);
    await waitFor(() => expect(set).toHaveBeenCalled());
    expect(set.mock.calls[0]![0]).not.toHaveProperty("language");
  });

  it("a refused save puts the switch back and says so", async () => {
    const prefs = await notifications.prefs();
    vi.spyOn(notifications, "setPrefs").mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    render(<><Toaster /><NotifSection initial={prefs} enabled={() => true} /></>);
    await user.click(screen.getByRole("button", { name: /New followers/ }));
    const sw = within(screen.getByRole("dialog", { name: "New followers" })).getByRole("switch", { name: "In the app" });
    expect(sw).toBeChecked();
    await user.click(sw);
    expect(await screen.findByText("Could not save. Your choice was put back.")).toBeInTheDocument();
    expect(sw).toBeChecked();
  });
});
