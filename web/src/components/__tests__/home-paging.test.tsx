import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { failNextFeedAction } from "@/lib/api/mock/feedsocial";
import { feed } from "@/lib/api";
import type { FeedStatus, Timeline } from "@/lib/api/feed";
import HomePage from "@/app/(app)/home/page";
import PostPage from "@/app/(app)/home/post/[id]/page";
import { Composer } from "../feed/Composer";
import { PostMedia } from "../feed/PostMedia";
import { Suggestions } from "../feed/Suggestions";
import { Toaster, clearToasts } from "../kit";

let params: Record<string, string> = {};
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/home", useSearchParams: () => new URLSearchParams(),
  useParams: () => params,
}));

beforeEach(() => { setMockMode(true); resetMock(); clearToasts(); params = {}; window.sessionStorage.clear(); window.localStorage.clear(); });
afterEach(() => { vi.restoreAllMocks(); });

/** Several mock pages in a row: generous under a loaded machine. Every wait for a mock page uses SLOW (the default
 * 1 s flaked under load), and a test that waits for several pages gets TEST_MS in all, not the default 5 s. */
const SLOW = { timeout: 5000 };
const TEST_MS = 30000;
const RETRY = "The feed did not accept this request just now. Try again in a moment.";
const s = (id: string, text: string): FeedStatus => ({ id, account_id: "m_u_lin", text, created_at: new Date().toISOString(),
  author: { user_id: "u_lin", display_name: "Lin Haoran" } });

describe("Home paging", { timeout: TEST_MS }, () => {
  it("loads older pages on request, reads through pages that come back empty, and ends with the caught-up marker", async () => {
    const spy = vi.spyOn(feed, "homeTimeline");
    const user = userEvent.setup();
    render(<HomePage />);
    expect(await screen.findAllByRole("article", {}, SLOW)).toHaveLength(6);  // the mock pages in sixes
    expect(screen.queryByText("You're all caught up")).toBeNull();  // more to come: no end marker yet
    await user.click(screen.getByRole("button", { name: "Load more posts" }));
    expect(await screen.findByText(/Before\/after of the gap-filled series/, {}, SLOW)).toBeInTheDocument();
    // the next page holds only posts this member does not see (empty, cursor still set): read on to the one after
    await user.click(await screen.findByRole("button", { name: "Load more posts" }, SLOW));
    expect(await screen.findByText(/two weeks, and the bias/, {}, SLOW)).toBeInTheDocument();
    expect(spy.mock.calls.map((c) => c[1] ?? null)).toEqual([null, "a4", "a10", "h6"]);
    expect(screen.queryByText("You're all caught up")).toBeNull();
    await user.click(await screen.findByRole("button", { name: "Load more posts" }, SLOW));
    expect(await screen.findByText("You're all caught up", {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more posts" })).toBeNull();
    expect(screen.queryByText("A post this member does not see.")).toBeNull();
    const ids = screen.getAllByRole("article").map((a) => a.getAttribute("aria-labelledby"));
    expect(new Set(ids).size).toBe(ids.length);  // nothing twice
  });

  it("a refused next page says so calmly and keeps the list; Try again loads it", async () => {
    const real = feed.homeTimeline;
    vi.spyOn(feed, "homeTimeline").mockImplementation((limit, maxId) => (maxId
      ? Promise.reject(new ApiError(503, RETRY, RETRY, { detail: RETRY, code: "feed_retry" })) : real(limit, maxId)));
    const user = userEvent.setup();
    render(<HomePage />);
    await screen.findAllByRole("article", {}, SLOW);
    await user.click(screen.getByRole("button", { name: "Load more posts" }));
    expect(await screen.findByText(RETRY, {}, SLOW)).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(6);
    expect(screen.queryByText(/Connect your feed/)).toBeNull();  // a retry, not the reconnect step
    vi.mocked(feed.homeTimeline).mockImplementation(real);
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Before\/after of the gap-filled series/, {}, SLOW)).toBeInTheDocument();
  });

  it("For you starts again from the top, without an error, when its cursor expired", async () => {
    const page1: Timeline = { items: [s("x1", "first page post")], feed_linked: true, ranker: "personal", next_max_id: "fy1.old.20" };
    const spy = vi.spyOn(feed, "forYouTimeline")
      .mockResolvedValueOnce(page1)
      .mockRejectedValueOnce(new ApiError(410, "This list changed.", { code: "cursor_expired" }))
      .mockResolvedValueOnce({ ...page1, items: [s("x2", "fresh first page")], next_max_id: null });
    const user = userEvent.setup();
    render(<HomePage />);
    await user.click(await screen.findByRole("tab", { name: "For you" }, SLOW));
    await screen.findByText("first page post", {}, SLOW);
    await user.click(screen.getByRole("button", { name: "Load more posts" }));
    expect(await screen.findByText("fresh first page", {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(spy.mock.calls.map((c) => c[2] ?? null)).toEqual([null, "fy1.old.20", null]);
  });

  it("explains the Following tab once, not on every visit (review N10)", async () => {
    const { unmount } = render(<HomePage />);
    expect(await screen.findByText(/Nothing here is ranked/, {}, SLOW)).toBeInTheDocument();
    unmount();
    render(<HomePage />);
    await screen.findAllByRole("article", {}, SLOW);
    expect(screen.queryByText(/Nothing here is ranked/)).toBeNull();
  });
});

describe("Post page", { timeout: TEST_MS }, () => {
  it("has a ‹ Home top bar titled Post, explains replies it does not show, and keeps a reply bar", async () => {
    params = { id: "s1" };
    render(<PostPage />);
    expect(await screen.findByRole("heading", { level: 1, name: "Post" }, SLOW)).toBeInTheDocument();
    const replies = await screen.findByRole("region", { name: "Replies" }, SLOW);
    expect(within(replies).getAllByRole("article")).toHaveLength(3);  // the count says 4: one is from a muted member
    expect(replies).toHaveTextContent("Not shown here (1)");
    expect(screen.queryByText(/No replies yet/)).toBeNull();
    expect(screen.getByRole("button", { name: "Write a reply…" })).toBeInTheDocument();
    expect(screen.queryByText(/Back to Home/)).toBeNull();
  });
});

describe("Composer", () => {
  it("shows the character count only near the limit, and names the content warning in words", () => {
    render(<Composer onPosted={() => {}} />);
    const box = screen.getByLabelText("Your post");
    fireEvent.change(box, { target: { value: "short" } });
    expect(screen.queryByText(/^\d+ left$/)).toBeNull();
    fireEvent.change(box, { target: { value: "x".repeat(458) } });
    expect(screen.getByText("42 left")).toBeInTheDocument();
    fireEvent.change(box, { target: { value: "x".repeat(510) } });
    expect(screen.getByText("10 over")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Post" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Content warning" })).toHaveTextContent("Content warning");
  });
});

describe("Suggestions", () => {
  it("follows at once and rolls back with a message when the feed refuses", async () => {
    const user = userEvent.setup();
    render(<><Suggestions /><Toaster /></>);
    const follow = await screen.findByRole("button", { name: "Follow Sofía Ramírez" });
    await user.click(follow);
    expect(await screen.findByRole("button", { name: "Stop following Sofía Ramírez" })).toHaveAttribute("aria-pressed", "true");
    expect((await feed.following(["u_sofia"])).following.u_sofia).toBe(true);
    failNextFeedAction("follow");
    await user.click(screen.getByRole("button", { name: "Stop following Sofía Ramírez" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not update the follow.");
    expect(screen.getByRole("button", { name: "Stop following Sofía Ramírez" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByText("person")).toBeNull();  // no "PERSON" pill where an action belongs (review M78)
  });
});

describe("Lightbox", () => {
  const photos = ["One", "Two", "Three"].map((d, i) => ({ id: `m${i}`, type: "image" as const, url: `https://feed.example/${i}.png`,
    preview_url: `https://feed.example/${i}_s.png`, description: `Photo ${d}` }));

  it("opens full screen, moves with the arrow keys and the side buttons, and closes with Escape back to the photo", async () => {
    const user = userEvent.setup();
    render(<PostMedia media={photos} />);
    const second = screen.getByRole("button", { name: "Photo Two" });
    await user.click(second);
    const box = await screen.findByRole("dialog", { name: "Photo 2 of 3" });
    expect(within(box).getByRole("img", { name: "Photo Two" })).toHaveAttribute("src", "https://feed.example/1.png");
    expect(box).toHaveTextContent("2 of 3");
    await user.keyboard("{ArrowRight}");
    expect(await screen.findByRole("dialog", { name: "Photo 3 of 3" })).toHaveTextContent("Photo Three");
    expect(screen.getByRole("button", { name: "Next photo" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Previous photo" }));
    expect(await screen.findByRole("dialog", { name: "Photo 2 of 3" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(second).toHaveFocus();
  });
});
