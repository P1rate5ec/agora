import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { EmptyState, PageFade, Tabs } from "../kit";
import { FeedLinkEmpty } from "../FeedLink";
import { ThemeColor } from "../ThemeColor";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { feedLink } from "@/lib/api/account";

vi.mock("next/navigation", () => ({ usePathname: () => "/home", useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("empty states", () => {
  it("the big one leads with a primary button; the compact one inside a section stays outlined", () => {
    const { rerender } = render(<EmptyState title="Nothing yet" actions={[{ label: "Discover people", href: "/discover" }, { label: "Later", onClick: () => {} }]} />);
    expect(screen.getByRole("link", { name: "Discover people" })).toHaveClass("btn-primary");
    expect(screen.getByRole("button", { name: "Later" })).not.toHaveClass("btn-primary");
    rerender(<EmptyState compact title="Nothing yet" actions={[{ label: "Discover people", href: "/discover" }]} />);
    expect(screen.getByRole("link", { name: "Discover people" })).not.toHaveClass("btn-primary");
  });

  it("Home without a feed: one heading, one button; a failed start says so beside it", async () => {
    vi.spyOn(feedLink, "status").mockResolvedValue({ linked: false } as never);
    vi.spyOn(feedLink, "start").mockRejectedValue(new Error("down"));
    render(<FeedLinkEmpty />);
    expect(await screen.findByRole("heading", { level: 2, name: "Connect your feed" })).toBeInTheDocument();
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(1);
    act(() => buttons[0]!.click());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect your feed" })).toBeEnabled();
  });
});

describe("tabs", () => {
  it("watches every tab, so the underline follows when a count arrives late", () => {
    const seen: Element[] = [];
    vi.stubGlobal("ResizeObserver", class { observe(el: Element) { seen.push(el); } unobserve() {} disconnect() {} });
    render(<Tabs label="Moderation" value="b" onChange={() => {}} items={[{ id: "a", label: "Reports" }, { id: "b", label: "Member" }]} />);
    for (const tab of screen.getAllByRole("tab")) expect(seen).toContain(tab);
  });
});

describe("page changes", () => {
  it("keep what is on the page (no remount) and follow the route", () => {
    const { rerender } = render(<PageFade routeKey="/home"><input aria-label="Draft" defaultValue="" /></PageFade>);
    const box = screen.getByLabelText<HTMLInputElement>("Draft");
    box.value = "half a thought";
    rerender(<PageFade routeKey="/discover"><input aria-label="Draft" defaultValue="" /></PageFade>);
    expect(screen.getByLabelText("Draft")).toBe(box);
    expect(box.value).toBe("half a thought");
  });
});

describe("the browser bar", () => {
  it("takes the page's own background and follows a theme change", async () => {
    const meta = document.createElement("meta");
    meta.name = "theme-color";
    const css = document.createElement("style");
    css.textContent = ':root { --bg: #15111e; } :root[data-theme="light"] { --bg: #faf7fd; }';
    document.head.append(meta, css);
    render(<ThemeColor />);
    expect(meta.content).toBe("#15111e");
    document.documentElement.setAttribute("data-theme", "light");
    await waitFor(() => expect(meta.content).toBe("#faf7fd"));
    document.documentElement.removeAttribute("data-theme");
    meta.remove();
    css.remove();
  });
});
