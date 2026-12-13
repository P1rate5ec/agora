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
  it("leaves the Collision of the Week person out of the queue", async () => {
    page();
    await screen.findAllByRole("article");
    expect(await screen.findByRole("heading", { name: "Lin Haoran", level: 2 })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Lin Haoran", level: 3 })).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(2);
  });

  it("skip is sent at once; Undo calls the server's undo and brings the card back", async () => {
    const skip = vi.spyOn(matching, "skip");
    const unskip = vi.spyOn(matching, "unskip");
    const user = userEvent.setup();
    page();
    await screen.findAllByRole("article");
    await user.click(screen.getAllByRole("button", { name: "Skip" })[0]!);
    expect(await screen.findByText("Skipped Sofía Ramírez.")).toBeInTheDocument();
    expect(skip).toHaveBeenCalledWith("u_sofia");
    expect(screen.getAllByRole("article")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getAllByRole("article")).toHaveLength(2);
    await waitFor(() => expect(unskip).toHaveBeenCalledWith("u_sofia"));
  });

  it("save shows the person under Saved for later at once; Undo unsaves", async () => {
    const save = vi.spyOn(matching, "save");
    const unsave = vi.spyOn(matching, "unsave");
    const user = userEvent.setup();
    page();
    await screen.findAllByRole("article");
    await user.click(screen.getAllByRole("button", { name: "Save" })[0]!);
    expect(await screen.findByText("Saved Sofía Ramírez for later.")).toBeInTheDocument();
    expect(save).toHaveBeenCalledWith("u_sofia");
    const savedSec = screen.getByRole("region", { name: "Saved for later" });
    expect(within(savedSec).getByRole("link", { name: "Sofía Ramírez" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(unsave).toHaveBeenCalledWith("u_sofia"));
    expect(within(savedSec).queryByRole("link", { name: "Sofía Ramírez" })).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(2);
  });

  it("a refused skip puts the card back and says why", async () => {
    vi.spyOn(matching, "skip").mockRejectedValue(new ApiError(404, "This member is no longer here."));
    const user = userEvent.setup();
    page();
    await screen.findAllByRole("article");
    await user.click(screen.getAllByRole("button", { name: "Skip" })[0]!);
    expect(await screen.findByText("This member is no longer here.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(2));
  });

  it("never shows the match score", async () => {
    const { container } = page();
    await screen.findAllByRole("article");
    const sug = await matching.suggestions();
    for (const s of sug) expect(container.textContent).not.toContain(String(s.score));
  });

  it("connects from a sheet: sends the note, removes the card and confirms", async () => {
    const send = vi.spyOn(requests, "send");
    const user = userEvent.setup();
    page();
    const card = (await screen.findAllByRole("article"))[0]!;
    await user.click(within(card).getByRole("button", { name: "Connect" }));
    const sheet = await screen.findByRole("dialog", { name: "Connect with Sofía Ramírez" });
    expect(within(sheet).getByLabelText("Short note")).toHaveAttribute("maxLength", "500");
    expect(sheet).toHaveTextContent(/AI agents cannot send connect requests/);
    await user.type(within(sheet).getByLabelText("Short note"), "Bayes for counts?");
    await user.click(within(sheet).getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Request sent to Sofía Ramírez.")).toBeInTheDocument();
    expect(send).toHaveBeenCalledWith("u_sofia", "Bayes for counts?");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });

  it("a refused connect puts the card back and says why", async () => {
    vi.spyOn(requests, "send").mockRejectedValue(new ApiError(403, "This member blocked you."));
    const user = userEvent.setup();
    page();
    const card = (await screen.findAllByRole("article"))[0]!;
    await user.click(within(card).getByRole("button", { name: "Connect" }));
    await user.click(await screen.findByRole("button", { name: "Send request" }));
    expect(await screen.findByText("This member blocked you.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(2));
  });

  it("stops weekly intros from the card's More sheet, with an undo", async () => {
    const optIn = vi.spyOn(matching, "collisionOptIn");
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: "More about weekly intros" }));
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

  it("shows no colleagues section when there are none (the default)", async () => {
    page();
    await screen.findAllByRole("article");
    await act(async () => {});
    expect(screen.queryByRole("heading", { name: "People you already publish with" })).toBeNull();
  });

  it("lists people the member already publishes with, apart from the suggestions", async () => {
    vi.spyOn(matching, "colleagues").mockResolvedValue([
      { user_id: "u_col", display_name: "Col Ito", headline: "Postdoc · Biology", fields: ["Biology"], score: 0.4, why: "", cross_field: false, shelf: "known_colleague" },
    ]);
    page();
    const section = (await screen.findByRole("heading", { name: "People you already publish with" })).closest("section")!;
    expect(within(section).getByRole("link", { name: "Col Ito" })).toHaveAttribute("href", "/profile/u_col");
    expect(within(section).getByText("Postdoc · Biology")).toBeInTheDocument();
    expect(within(section).queryByText(/0\.4/)).toBeNull(); // no score
  });

  it("stays quiet when the colleagues list cannot be loaded", async () => {
    vi.spyOn(matching, "colleagues").mockRejectedValue(new ApiError(500, "Colleagues are down."));
    page();
    await screen.findAllByRole("article");
    await act(async () => {});
    expect(screen.queryByText("Colleagues are down.")).toBeNull();
    expect(screen.queryByRole("heading", { name: "People you already publish with" })).toBeNull();
  });

  it("shows one error box, not one per section, when matching is down", async () => {
    vi.spyOn(matching, "suggestions").mockRejectedValueOnce(new ApiError(500, "Matching is down."));
    vi.spyOn(matching, "collision").mockRejectedValueOnce(new ApiError(500, "Matching is down."));
    page();
    await screen.findByText("Matching is down.");
    await act(async () => {});
    expect(screen.getAllByText("Matching is down.")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: /Collision of the week/i })).not.toBeInTheDocument();
  });
});
