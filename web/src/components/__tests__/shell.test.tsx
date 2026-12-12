import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { AppShell } from "../AppShell";
import { PageHeader } from "../ui";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { setSession, devSession } from "@/lib/auth/session";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/home", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); setSession(devSession("u_ada")); document.documentElement.removeAttribute("data-theme"); });

const shell = (children: React.ReactNode = <p>content</p>) => render(<AuthProvider><AppShell>{children}</AppShell></AuthProvider>);

describe("app shell (redesign 2.2 / 2.3)", () => {
  it("the page header's title goes to the phone top bar", async () => {
    shell(<PageHeader title="Your feed" topBarTitle="Feed" subtitle="Posts from people you follow." />);
    const bar = (await screen.findByRole("button", { name: "Menu" })).closest("header")!;
    await vi.waitFor(() => expect(within(bar).getByText("Feed")).toBeInTheDocument());
    // The h1 stays in the document for screen readers (CSS hides it on phones).
    expect(screen.getByRole("heading", { level: 1, name: "Your feed" })).toBeInTheDocument();
  });

  it("the drawer traps focus and closes on a backdrop tap and on a swipe left", async () => {
    const user = userEvent.setup();
    const { container } = shell();
    const menu = await screen.findByRole("button", { name: "Menu" });
    await user.click(menu);
    const drawer = screen.getByRole("navigation", { name: "Main" });
    expect(screen.getByRole("button", { name: "Close menu" })).toHaveFocus();
    await user.tab({ shift: true }); // from the first focusable, Shift+Tab wraps to the last one inside the drawer
    expect(drawer.contains(document.activeElement)).toBe(true);
    await user.click(container.querySelector(".drawer-backdrop")!);
    expect(menu).toHaveAttribute("aria-expanded", "false");
    expect(menu).toHaveFocus();

    await user.click(menu);
    fireEvent.pointerDown(drawer, { pointerId: 2, clientX: 250, clientY: 300, button: 0, pointerType: "touch" });
    fireEvent.pointerMove(drawer, { pointerId: 2, clientX: 200, clientY: 302, pointerType: "touch" });
    fireEvent.pointerMove(drawer, { pointerId: 2, clientX: 120, clientY: 305, pointerType: "touch" });
    fireEvent.pointerUp(drawer, { pointerId: 2, clientX: 120, clientY: 305, pointerType: "touch" });
    expect(menu).toHaveAttribute("aria-expanded", "false");
  });

  it("the account avatar opens a menu with settings, help, a theme switch and sign-out; Escape closes it", async () => {
    const user = userEvent.setup();
    shell();
    const [avatar] = await screen.findAllByRole("button", { name: "Account" });
    await user.click(avatar!);
    expect(avatar).toHaveAttribute("aria-expanded", "true");
    const menu = screen.getByRole("group", { name: "Account" });
    expect(within(menu).getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");
    expect(within(menu).getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help");
    expect(within(menu).getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    const theme = within(menu).getByRole("group", { name: "Theme" });
    await user.click(within(theme).getByRole("button", { name: "Sumi (墨)" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("sumi");
    expect(within(theme).getByRole("button", { name: "Sumi (墨)" })).toHaveAttribute("aria-pressed", "true");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("group", { name: "Account" })).toBeNull();
    expect(avatar).toHaveFocus();
    document.documentElement.removeAttribute("data-theme");
  });

  it("toasts raised anywhere show in the shell's live region", async () => {
    const { toast, clearToasts } = await import("../kit/Toast");
    shell();
    await screen.findByText("content");
    const { act } = await import("@testing-library/react");
    act(() => { toast("Request sent"); });
    expect(screen.getByRole("region", { name: "Status messages" })).toHaveTextContent("Request sent");
    act(() => { clearToasts(); });
  });
});
