import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { matching, requests } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import * as http from "@/lib/api/http";
import { Toaster, clearToasts } from "@/components/kit";
import { useDeferredCommit } from "@/components/useDeferredCommit";
import DiscoverPage from "../page";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/discover", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { clearToasts(); vi.restoreAllMocks(); vi.useRealTimers(); });

const page = () => render(<><Toaster /><DiscoverPage /></>);

describe("useDeferredCommit", () => {
  it("runs when the toast closes, not when cancelled, once only, and at once on unmount", () => {
    const a = vi.fn(), b = vi.fn(), c = vi.fn();
    const { result, unmount } = renderHook(() => useDeferredCommit());
    const commitA = result.current.schedule("a", a);
    result.current.schedule("b", b);
    expect(result.current.cancel("b")).toBe(true);
    expect(a).not.toHaveBeenCalled();
    commitA();
    commitA();
    expect(a).toHaveBeenCalledOnce();
    expect(b).not.toHaveBeenCalled();
    expect(result.current.cancel("a")).toBe(false); // already sent: too late to undo
    result.current.schedule("c", c);
    unmount();
    expect(c).toHaveBeenCalledOnce();
  });

  it("a stale commit from an earlier toast does not send a newer action early", () => {
    const first = vi.fn(), second = vi.fn();
    const { result } = renderHook(() => useDeferredCommit());
    const old = result.current.schedule("x", first);
    result.current.schedule("x", second);
    old();
    expect(first).not.toHaveBeenCalled();
    expect(second).not.toHaveBeenCalled();
  });

  it("flushes waiting actions with keepalive when the page is hidden", () => {
    const keep = vi.spyOn(http, "withKeepalive");
    const run = vi.fn();
    const { result } = renderHook(() => useDeferredCommit());
    result.current.schedule("p", run);
    window.dispatchEvent(new Event("pagehide"));
    expect(run).toHaveBeenCalledOnce();
    expect(keep).toHaveBeenCalledOnce();
    window.dispatchEvent(new Event("pagehide"));
    expect(run).toHaveBeenCalledOnce();
  });
});

describe("Discover suggestions", () => {
  it("skip waits for the undo window; Undo brings the card back and nothing is sent", async () => {
    const skip = vi.spyOn(matching, "skip");
    const user = userEvent.setup();
    page();
    await screen.findAllByRole("article");
    await user.click(screen.getAllByRole("button", { name: "Skip" })[0]!);
    expect(await screen.findByText("Skipped Lin Haoran.")).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(skip).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getAllByRole("article")).toHaveLength(3);
    expect(screen.getByRole("heading", { name: "Lin Haoran", level: 3 })).toBeInTheDocument();
    expect(skip).not.toHaveBeenCalled();
  });

  it("sends the skip exactly when the undo toast closes", async () => {
    const skip = vi.spyOn(matching, "skip");
    const user = userEvent.setup();
    page();
    await screen.findAllByRole("article");
    await user.click(screen.getAllByRole("button", { name: "Skip" })[0]!);
    await screen.findByText("Skipped Lin Haoran.");
    expect(skip).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(skip).toHaveBeenCalledOnce();
    expect(skip).toHaveBeenCalledWith("u_lin");
  });

  it("sends a waiting skip when the member leaves the page", async () => {
    const skip = vi.spyOn(matching, "skip");
    const user = userEvent.setup();
    const { unmount } = page();
    await screen.findAllByRole("article");
    await user.click(screen.getAllByRole("button", { name: "Skip" })[0]!);
    await screen.findByText("Skipped Lin Haoran.");
    unmount();
    expect(skip).toHaveBeenCalledWith("u_lin");
  });

  it("connects from a sheet: sends the note, removes the card and confirms", async () => {
    const send = vi.spyOn(requests, "send");
    const user = userEvent.setup();
    page();
    const card = (await screen.findAllByRole("article"))[1]!;
    await user.click(within(card).getByRole("button", { name: "Connect" }));
    const sheet = await screen.findByRole("dialog", { name: "Connect with Sofía Ramírez" });
    expect(within(sheet).getByLabelText("Short note")).toHaveAttribute("maxLength", "500");
    expect(sheet).toHaveTextContent(/AI agents cannot send connect requests/);
    await user.type(within(sheet).getByLabelText("Short note"), "Bayes for counts?");
    await user.click(within(sheet).getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Request sent to Sofía Ramírez.")).toBeInTheDocument();
    expect(send).toHaveBeenCalledWith("u_sofia", "Bayes for counts?");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(2);
  });

  it("a refused connect puts the card back and says why", async () => {
    vi.spyOn(requests, "send").mockRejectedValue(new ApiError(403, "This member blocked you."));
    const user = userEvent.setup();
    page();
    const card = (await screen.findAllByRole("article"))[0]!;
    await user.click(within(card).getByRole("button", { name: "Connect" }));
    await user.click(await screen.findByRole("button", { name: "Send request" }));
    expect(await screen.findByText("This member blocked you.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(3));
  });

  it("stops weekly intros from the quiet link, with an undo", async () => {
    const optIn = vi.spyOn(matching, "collisionOptIn");
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: "Stop weekly intros" }));
    expect(optIn).toHaveBeenCalledWith(false);
    expect(await screen.findByText("Weekly intros stopped.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Opt in" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(optIn).toHaveBeenLastCalledWith(true));
  });

  it("shows an empty state with actions when every suggestion is handled", async () => {
    vi.spyOn(matching, "suggestions").mockResolvedValue([]);
    page();
    expect(await screen.findByText("You are all caught up")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Improve your profile" })).toHaveAttribute("href", "/profile");
  });

  it("shows an error with a retry", async () => {
    const spy = vi.spyOn(matching, "suggestions").mockRejectedValueOnce(new ApiError(500, "Matching is down."));
    const user = userEvent.setup();
    page();
    const alert = (await screen.findByText("Matching is down.")).closest<HTMLElement>("[role=alert]")!;
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    await act(async () => {});
    expect(spy).toHaveBeenCalledTimes(2);
  });
});
