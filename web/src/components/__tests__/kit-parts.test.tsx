import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import path from "node:path";
import { useState } from "react";
import { Tabs, TabPanel } from "../kit/Tabs";
import { useInfiniteScroll } from "../kit/useInfiniteScroll";
import { Skeleton } from "../kit/Skeleton";
import { EmptyState, ErrorState } from "../kit/States";
import { Fab, IconButton } from "../kit/Buttons";
import { Avatar, initialsOf } from "../kit/Avatar";
import { PullToRefresh } from "../kit/PullToRefresh";
import { fadeIn, pop, prefersReducedMotion } from "../kit/motion";
import { Toaster, clearToasts, toast } from "../kit/Toast";
import { ActionItem, ActionList, ActionNote } from "../kit/ActionSheet";
import { useDragDismiss } from "../kit/useDragDismiss";
import { TopBarTitleProvider, useTopBarAction, useTopBarTitle, useTopBarTitleValue } from "../kit/topBar";
import { MobileBar } from "../MobileNav";
import { PageHeader } from "../ui";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

afterEach(() => { document.documentElement.removeAttribute("data-motion"); vi.unstubAllGlobals(); });

function TabsHarness() {
  const [v, setV] = useState("following");
  return (
    <>
      <Tabs base="feed" label="Feed" value={v} onChange={setV}
        items={[{ id: "following", label: "Following" }, { id: "foryou", label: "For you", count: 3 }, { id: "saved", label: "Saved" }]} />
      <TabPanel base="feed" id={v}><p>panel {v}</p></TabPanel>
    </>
  );
}

describe("Tabs", () => {
  it("follows the ARIA tabs pattern: roving tabindex, arrows wrap, Home/End, labelled panel", async () => {
    const user = userEvent.setup();
    render(<TabsHarness />);
    const list = screen.getByRole("tablist", { name: "Feed" });
    const tabs = screen.getAllByRole("tab");
    expect(list).toBeInTheDocument();
    expect(tabs.map((t) => t.tabIndex)).toEqual([0, -1, -1]);
    expect(screen.getByRole("tabpanel", { name: "Following" })).toHaveTextContent("panel following");
    tabs[0]!.focus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: /For you/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: /For you/ })).toHaveFocus();
    await user.keyboard("{End}");
    expect(screen.getByRole("tab", { name: "Saved" })).toHaveFocus();
    await user.keyboard("{ArrowRight}"); // wraps
    expect(screen.getByRole("tab", { name: "Following" })).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Saved" })).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{Home}");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("panel following");
  });
});

describe("useInfiniteScroll", () => {
  it("calls onLoadMore when the sentinel intersects, and not while loading or when there is no more", () => {
    const observers: { cb: IntersectionObserverCallback }[] = [];
    vi.stubGlobal("IntersectionObserver", class {
      cb: IntersectionObserverCallback;
      constructor(cb: IntersectionObserverCallback) { this.cb = cb; observers.push(this); }
      observe() {} unobserve() {} disconnect() {}
    });
    const more = vi.fn();
    function List({ hasMore, loading }: { hasMore: boolean; loading: boolean }) {
      const ref = useInfiniteScroll({ onLoadMore: more, hasMore, loading });
      return <div ref={ref} data-testid="sentinel" />;
    }
    const fire = (hit: boolean) => act(() => {
      observers.at(-1)!.cb([{ isIntersecting: hit } as IntersectionObserverEntry], {} as IntersectionObserver);
    });
    const { rerender } = render(<List hasMore loading={false} />);
    fire(false);
    expect(more).not.toHaveBeenCalled();
    fire(true);
    expect(more).toHaveBeenCalledTimes(1);
    rerender(<List hasMore loading />);
    fire(true);
    expect(more).toHaveBeenCalledTimes(1);
    rerender(<List hasMore={false} loading={false} />);
    fire(true);
    expect(more).toHaveBeenCalledTimes(1);
  });
});

describe("reduced motion", () => {
  it("pop and the page fade do nothing when the member chose reduce or the device asks", () => {
    const el = document.createElement("span");
    el.animate = vi.fn() as unknown as typeof el.animate;
    expect(pop(el)).toBe(true);
    expect(el.classList.contains("kit-pop")).toBe(true);
    expect(fadeIn(el)).toBe(true);
    el.classList.remove("kit-pop");
    document.documentElement.setAttribute("data-motion", "reduce");
    expect(prefersReducedMotion()).toBe(true);
    expect(pop(el)).toBe(false);
    expect(fadeIn(el)).toBe(false);
    expect(el.classList.contains("kit-pop")).toBe(false);
    document.documentElement.removeAttribute("data-motion");
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce"), addEventListener() {}, removeEventListener() {} }));
    expect(prefersReducedMotion()).toBe(true);
    document.documentElement.setAttribute("data-motion", "allow");
    expect(prefersReducedMotion()).toBe(false);
  });

  it("kit.css turns every kit animation off under reduced motion (A6)", () => {
    const css = readFileSync(path.resolve(import.meta.dirname, "../../styles/kit.css"), "utf8");
    const animated = [...css.matchAll(/^\.([a-z0-9-]+)[^{]*\{[^}]*animation:\s*kit-/gm)].map((m) => m[1]!);
    expect(animated.length).toBeGreaterThan(4);
    const reduce = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
    for (const cls of animated) expect(reduce).toContain(`.${cls}`);
    expect(css).toMatch(/:root\[data-motion="reduce"\][^{]*\.kit-sk/);
  });
});

describe("Skeleton, states and buttons", () => {
  it("announces loading once and hides the shapes", () => {
    const { container } = render(<Skeleton variant="post" count={3} />);
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.getByRole("status", { name: "Loading" })).toHaveAttribute("aria-busy", "true");
    expect(container.querySelectorAll(".kit-sk-card")).toHaveLength(3);
    expect([...container.querySelectorAll(".kit-sk")].every((s) => s.getAttribute("aria-hidden") === "true")).toBe(true);
  });

  it("EmptyState shows at most two actions, the first primary", () => {
    render(<EmptyState title="Your feed is quiet" text="Follow researchers to see their posts."
      actions={[{ label: "Discover people", href: "/discover" }, { label: "Post", onClick: () => {} }, { label: "Third" }]} />);
    expect(screen.getByRole("link", { name: "Discover people" })).toHaveClass("btn-primary");
    expect(screen.getByRole("button", { name: "Post" })).not.toHaveClass("btn-primary");
    expect(screen.queryByText("Third")).toBeNull();
  });

  it("ErrorState retries and points to support after three failures", async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    render(<ErrorState message="Could not load" onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Could not load");
    for (let i = 0; i < 3; i++) await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledTimes(3);
    expect(screen.getByRole("link", { name: /Contact support/ })).toHaveAttribute("href", "/help");
  });

  it("IconButton and Fab have accessible names; Avatar makes initials", async () => {
    const user = userEvent.setup();
    const like = vi.fn();
    render(<><IconButton label="Like" icon="star" count={4} pressed={false} onClick={like} /><Fab label="Write a post" href="/home#compose" /></>);
    await user.click(screen.getByRole("button", { name: "Like" }));
    expect(like).toHaveBeenCalled();
    // The count is read once, as the description, not twice in the name (review D4).
    expect(screen.getByRole("button", { name: "Like" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "Like" })).toHaveAccessibleDescription("4");
    expect(screen.getByRole("link", { name: "Write a post" })).toHaveAttribute("href", "/home#compose");
    expect(initialsOf("Ada Okafor")).toBe("AO");
    expect(initialsOf("  ")).toBe("");
    render(<Avatar name="Lin Haoran" labelled />);
    expect(screen.getByRole("img", { name: "Lin Haoran" })).toHaveTextContent("LH");
  });
});

describe("PullToRefresh", () => {
  it("refreshes after a long enough pull at the top, not after a short one", async () => {
    const refresh = vi.fn(() => Promise.resolve());
    render(<PullToRefresh onRefresh={refresh}><p>feed</p></PullToRefresh>);
    const area = screen.getByText("feed").closest(".kit-ptr")!;
    const pull = async (dy: number) => {
      fireEvent.touchStart(area, { touches: [{ clientX: 10, clientY: 10 }] });
      fireEvent.touchMove(area, { touches: [{ clientX: 10, clientY: 10 + dy }] });
      await act(async () => { fireEvent.touchEnd(area, { touches: [] }); });
    };
    await pull(40);
    expect(refresh).not.toHaveBeenCalled();
    await pull(200);
    expect(refresh).toHaveBeenCalledTimes(1);
  });
});

describe("top bar title", () => {
  it("the latest mounted screen sets the title and gives it back on unmount", () => {
    function Bar() { return <span data-testid="bar">{useTopBarTitleValue() ?? "none"}</span>; }
    function Screen({ title }: { title: string }) { useTopBarTitle(title); return null; }
    const { rerender } = render(<TopBarTitleProvider><Bar /><Screen title="Home" /></TopBarTitleProvider>);
    expect(screen.getByTestId("bar")).toHaveTextContent("Home");
    rerender(<TopBarTitleProvider><Bar /><Screen title="Home" /><Screen title="Question" /></TopBarTitleProvider>);
    expect(screen.getByTestId("bar")).toHaveTextContent("Question");
    rerender(<TopBarTitleProvider><Bar /></TopBarTitleProvider>);
    expect(screen.getByTestId("bar")).toHaveTextContent("none");
  });

  it("a screen's top-bar action takes the search button's place while mounted, and is not re-claimed every render", () => {
    const bar = <MobileBar title="Agora" open={false} onMenu={() => {}} menuRef={{ current: null }} />;
    const rendered = vi.fn();
    function Editor({ label }: { label: string }) {
      rendered();
      useTopBarAction(<IconButton label={label} icon="done" />, label);
      return null;
    }
    const { rerender } = render(<TopBarTitleProvider>{bar}</TopBarTitleProvider>);
    expect(screen.getByRole("link", { name: "Search" })).toBeInTheDocument();
    rerender(<TopBarTitleProvider>{bar}<Editor label="Save" /></TopBarTitleProvider>);
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Search" })).toBeNull();
    expect(rendered.mock.calls.length).toBeLessThan(5);  // no claim loop through the context
    rerender(<TopBarTitleProvider>{bar}<Editor label="Saved" /></TopBarTitleProvider>);
    expect(screen.getByRole("button", { name: "Saved" })).toBeInTheDocument();
    rerender(<TopBarTitleProvider>{bar}</TopBarTitleProvider>);
    expect(screen.getByRole("link", { name: "Search" })).toBeInTheDocument();
    rerender(<TopBarTitleProvider>{bar}<PageHeader title="Edit profile" topBarAction={<IconButton label="Done" icon="done" />} /></TopBarTitleProvider>);
    expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
  });
});

describe("wave 3 kit additions", () => {
  it("IconButton renders a non-glyph string icon as text instead of crashing", () => {
    render(<><IconButton label="Close" icon="×" /><IconButton label="More" icon="⋯" /><IconButton label="Write" icon="write" /></>);
    expect(screen.getByRole("button", { name: "Close" })).toHaveTextContent("×");
    expect(screen.getByRole("button", { name: "More" }).querySelector(".kit-icon-text")).toHaveTextContent("⋯");
    expect(screen.getByRole("button", { name: "Write" }).querySelector(".kit-icon-text")).toBeNull();
  });

  it("Avatar shape square adds the rounded-tile class", () => {
    const { container } = render(<><Avatar name="Plankton Club" shape="square" /><Avatar name="Ada Okafor" /></>);
    const [a, b] = container.querySelectorAll(".kit-avatar");
    expect(a).toHaveClass("kit-avatar-square");
    expect(b).not.toHaveClass("kit-avatar-square");
  });

  it("Tabs show a neutral count badge when asked", () => {
    render(<Tabs label="T" value="a" onChange={() => {}} items={[{ id: "a", label: "A", count: 3, countTone: "neutral" }, { id: "b", label: "B", count: 2 }]} />);
    const [a, b] = screen.getAllByRole("tab");
    expect(a!.querySelector(".kit-tab-count")).toHaveClass("is-neutral");
    expect(b!.querySelector(".kit-tab-count")).not.toHaveClass("is-neutral");
  });

  it("toast onClose fires once when the toast leaves, never when its action is pressed", async () => {
    const user = userEvent.setup();
    render(<Toaster />);
    const closedA = vi.fn(), closedB = vi.fn(), undo = vi.fn();
    act(() => { toast({ message: "A", action: { label: "Undo", onAction: undo }, onClose: closedA }); });
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(undo).toHaveBeenCalledOnce();
    expect(closedA).not.toHaveBeenCalled();
    act(() => { toast({ message: "B", onClose: closedB }); });
    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(closedB).toHaveBeenCalledOnce();
    act(() => { clearToasts(); });
    expect(closedB).toHaveBeenCalledOnce();
  });

  it("toast onClose fires on time-out and when pushed out by newer toasts", () => {
    vi.useFakeTimers();
    try {
      render(<Toaster />);
      const timed = vi.fn(), pushed = vi.fn();
      act(() => { toast({ message: "T", duration: 1000, onClose: timed }); });
      act(() => { vi.advanceTimersByTime(1200); });
      expect(timed).toHaveBeenCalledOnce();
      act(() => { toast({ message: "P", duration: 0, onClose: pushed }); toast("1"); toast("2"); toast("3"); });
      expect(pushed).toHaveBeenCalledOnce();
      // One at a time (M2): the newest replaced the others.
      expect(screen.getAllByText(/^[123P]$/).map((n) => n.textContent)).toEqual(["3"]);
      act(() => { clearToasts(); });
    } finally {
      vi.useRealTimers();
    }
  });

  it("ActionSheet rows: actions, links, radio choice and a note", async () => {
    const user = userEvent.setup();
    const pick = vi.fn(), act1 = vi.fn();
    render(<>
      <ActionList label="Menu"><ActionItem glyph="write" onClick={act1}>Edit</ActionItem><ActionItem href="/x">Open</ActionItem><ActionNote>Reported</ActionNote></ActionList>
      <ActionList radio label="Window"><ActionItem checked onClick={() => pick("day")}>Day</ActionItem><ActionItem onClick={() => pick("week")}>Week</ActionItem></ActionList>
    </>);
    await user.click(screen.getByRole("button", { name: "Edit" }));
    expect(act1).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/x");
    const group = screen.getByRole("radiogroup", { name: "Window" });
    expect(within(group).getByRole("radio", { name: "Day" })).toHaveAttribute("aria-checked", "true");
    await user.click(within(group).getByRole("radio", { name: "Week" }));
    expect(pick).toHaveBeenCalledWith("week");
  });

  it("useDragDismiss horizontal follows both ways and reports the side", () => {
    const sides: string[] = [];
    function Card() {
      const d = useDragDismiss({ direction: "horizontal", threshold: 50, onDismiss: (s) => sides.push(s) });
      return <div data-testid="c" data-offset={d.offset} {...d.handlers} />;
    }
    render(<Card />);
    const el = screen.getByTestId("c");
    const swipe = (to: number) => {
      fireEvent.pointerDown(el, { clientX: 100, clientY: 100, pointerId: 1, button: 0, pointerType: "touch" });
      fireEvent.pointerMove(el, { clientX: 100 + to / 2, clientY: 102, pointerId: 1, pointerType: "touch" });
      fireEvent.pointerMove(el, { clientX: 100 + to, clientY: 102, pointerId: 1, pointerType: "touch" });
      fireEvent.pointerUp(el, { clientX: 100 + to, clientY: 102, pointerId: 1, pointerType: "touch" });
    };
    swipe(-120);
    swipe(120);
    swipe(20);
    expect(sides).toEqual(["left", "right"]);
  });
});
