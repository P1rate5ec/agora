import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";
import { failNextFeedAction } from "@/lib/api/mock/feedsocial";
import { feed } from "@/lib/api";
import { moderation } from "@/lib/api/moderation";
import { ApiError } from "@/lib/api/http";
import HomePage from "@/app/(app)/home/page";
import PostPage from "@/app/(app)/home/post/[id]/page";
import { PostCard } from "../feed/PostCard";
import { Toaster, clearToasts } from "../kit";
import { chooseOption } from "@/test/select";

let params: Record<string, string> = {};
const nav = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: nav.push, replace: vi.fn() }), usePathname: () => "/home", useSearchParams: () => new URLSearchParams(),
  useParams: () => params,
}));

const now = () => new Date().toISOString();
const post = { id: "s42", account_id: "m1", text: "A post by Lin", created_at: now(), author: { user_id: "u_lin", display_name: "Lin" }, favourites: 2 };

function phone(on: boolean) {
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({
    matches: on, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => { setMockMode(true); resetMock(); clearToasts(); params = {}; });
afterEach(() => { vi.restoreAllMocks(); delete (window as { matchMedia?: unknown }).matchMedia; });

describe("Post card", () => {
  it("folds a post behind its content warning and opens a photo whole, with its ALT text", async () => {
    const user = userEvent.setup();
    render(<PostCard s={{ ...post, id: "s_cw", text: "the hidden result", spoiler_text: "unpublished data",
      media: [{ id: "m1", type: "image", url: "https://social.example/a.png", preview_url: "https://social.example/a_s.png", description: "A plot" }] }} />);
    expect(screen.getByText("unpublished data")).toBeInTheDocument();
    expect(screen.getByText("the hidden result")).not.toBeVisible();
    await user.click(screen.getByRole("button", { name: "Show post" }));
    expect(screen.getByText("the hidden result")).toBeVisible();
    const thumb = screen.getByRole("img", { name: "A plot" });
    expect(thumb).toHaveAttribute("referrerpolicy", "no-referrer");
    await user.click(screen.getByRole("button", { name: "A plot" }));
    const box = await screen.findByRole("dialog", { name: "Photo 1 of 1" });
    expect(within(box).getByRole("img", { name: "A plot" })).toHaveAttribute("src", "https://social.example/a.png");
    expect(box).toHaveTextContent("DescriptionA plot");
  });

  it("does not offer repost for a followers-only post, and names who reposted", () => {
    render(<PostCard s={{ ...post, visibility: "private", boosted_by: { user_id: "u_ada", display_name: "Ada" }, timeline_id: "w1" }} />);
    expect(screen.getByRole("button", { name: /^Repost/ })).toBeDisabled();
    expect(screen.getByText("Reposted by Ada")).toBeInTheDocument();
    expect(screen.getByText("Followers only")).toBeInTheDocument();
  });

  it("a refused like rolls back with an error toast", async () => {
    const user = userEvent.setup();
    render(<><PostCard s={{ ...post, id: "s1", favourites: 37 }} /><Toaster /></>);
    failNextFeedAction("like");
    await user.click(screen.getByRole("button", { name: "Like", description: "37" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not update the like.");
    expect(screen.getByRole("button", { name: "Like", description: "37" })).toHaveAttribute("aria-pressed", "false");
  });

  it("saving says it is private and can be undone from the toast", async () => {
    const user = userEvent.setup();
    render(<><PostCard s={{ ...post, id: "s1" }} /><Toaster /></>);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved. Only you can see it.")).toBeInTheDocument();
    expect((await feed.bookmarks()).items.map((s) => s.id)).toEqual(["s1"]);
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("button", { name: "Save" })).toHaveAttribute("aria-pressed", "false");
    await vi.waitFor(async () => expect((await feed.bookmarks()).items).toHaveLength(0));
  });

  it("reports from the overflow menu as a feed_status, without naming the author", async () => {
    const spy = vi.spyOn(moderation, "report");
    const user = userEvent.setup();
    render(<><PostCard s={post} /><Toaster /></>);
    await user.click(screen.getByRole("button", { name: "More options for this post" }));
    await user.click(await screen.findByRole("button", { name: /Report this post by Lin/ }));
    await chooseOption(screen.getByLabelText("Reason"), "harassment", user);
    await user.click(screen.getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(/moderators will review this post/)).toBeInTheDocument();
    expect(spy).toHaveBeenCalledWith({ kind: "feed_status", target_id: "s42", reason: "harassment", details: undefined });
    await user.click(screen.getByRole("button", { name: "More options for this post" }));
    expect(await screen.findByText("Reported")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Report this post/ })).toBeNull();
  });

  // Moved from the retired StatusCard tests (wave 3): the same behaviour, now on PostCard.
  it("renders post text as plain text and opens a discussion group from the menu", async () => {
    const user = userEvent.setup();
    render(<PostCard s={{ ...post, id: "s9", text: "<b>not html</b>" }} />);
    expect(screen.getByText("<b>not html</b>")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "More options for this post" }));
    await user.click(await screen.findByRole("button", { name: /Discuss/ }));
    await vi.waitFor(() => expect(nav.push).toHaveBeenCalledWith(expect.stringMatching(/^\/chats\//)));
  });

  it("a failed report says so and keeps the form", async () => {
    vi.spyOn(moderation, "report").mockRejectedValue(new ApiError(0, "Could not reach Agora."));
    const user = userEvent.setup();
    render(<><PostCard s={post} /><Toaster /></>);
    await user.click(screen.getByRole("button", { name: "More options for this post" }));
    await user.click(await screen.findByRole("button", { name: /Report this post by Lin/ }));
    await user.click(screen.getByRole("button", { name: "Send report" }));
    const sheet = screen.getByRole("dialog");
    expect(await within(sheet).findByRole("alert")).toHaveTextContent(/Could not reach Agora/);
    expect(within(sheet).getByRole("button", { name: "Send report" })).toBeInTheDocument();
  });

  it("a reply is posted from its sheet and counted on the card", async () => {
    const spy = vi.spyOn(feed, "reply").mockResolvedValue({ status_id: "s43", visibility: "public" });
    const user = userEvent.setup();
    render(<><PostCard s={{ ...post, replies: 0 }} /><Toaster /></>);
    await user.click(screen.getByRole("button", { name: /^Reply/ }));
    const sheet = await screen.findByRole("dialog");
    await user.type(within(sheet).getByRole("textbox"), "Which sites?");
    await user.click(within(sheet).getByRole("button", { name: /^(Reply|Post)/ }));
    await vi.waitFor(() => expect(spy).toHaveBeenCalledWith("s42", expect.objectContaining({ text: "Which sites?" })));
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("button", { name: /^Reply/ })).toHaveTextContent("1");
  });

  it("your own post offers Delete (after asking), never Report or Block", async () => {
    const remove = vi.spyOn(feed, "remove").mockResolvedValue({ deleted: true });
    const removed = vi.fn();
    const user = userEvent.setup();
    render(<PostCard s={{ ...post, mine: true }} onRemoved={removed} />);
    await user.click(screen.getByRole("button", { name: "More options for this post" }));
    const menu = await screen.findByRole("dialog");
    expect(within(menu).queryByRole("button", { name: /Report/ })).toBeNull();
    expect(within(menu).queryByRole("button", { name: /Block/ })).toBeNull();
    await user.click(within(menu).getByRole("button", { name: "Delete post" }));
    expect(remove).not.toHaveBeenCalled();
    expect(screen.getByText(/Delete this post for everyone\? This can't be undone\./)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await vi.waitFor(() => expect(removed).toHaveBeenCalledWith("s42"));
  });
});

describe("Home feed", () => {
  it("blocks an author from the menu after asking: their posts leave the feed, and Undo brings them back", async () => {
    const block = vi.spyOn(moderation, "block");
    const unblock = vi.spyOn(moderation, "unblock");
    const user = userEvent.setup();
    render(<><HomePage /><Toaster /></>);
    const lin = (await screen.findAllByRole("article"))[1]!;
    expect(lin).toHaveTextContent("Lin Haoran");
    await user.click(within(lin).getByRole("button", { name: "More options for this post" }));
    await user.click(await screen.findByRole("button", { name: "Block Lin Haoran" }));
    expect(block).not.toHaveBeenCalled();
    const sheet = screen.getByRole("dialog", { name: "Block Lin Haoran" });
    await user.click(within(sheet).getByRole("button", { name: "Block Lin Haoran" }));
    await vi.waitFor(() => expect(block).toHaveBeenCalledWith("u_lin"));
    expect(screen.queryByText(/clean Julia implementation/)).toBeNull();
    expect(screen.queryByText(/two diffusion ratios/)).toBeNull();  // every post of theirs leaves
    await user.click(await screen.findByRole("button", { name: "Undo" }));
    await vi.waitFor(() => expect(unblock).toHaveBeenCalledWith("u_lin"));
    expect(await screen.findByText(/clean Julia implementation/)).toBeInTheDocument();
  });

  it("your own post in the timeline offers Delete and never Block or Report (review M1)", async () => {
    const user = userEvent.setup();
    render(<HomePage />);
    const mine = (await screen.findAllByRole("article"))[0]!;
    expect(mine).toHaveTextContent("Ada Okafor");  // the signed-in mock member
    await user.click(within(mine).getByRole("button", { name: "More options for this post" }));
    const menu = await screen.findByRole("dialog");
    expect(within(menu).getByRole("button", { name: "Delete post" })).toBeInTheDocument();
    expect(within(menu).queryByRole("button", { name: /Block/ })).toBeNull();
    expect(within(menu).queryByRole("button", { name: /Report/ })).toBeNull();
  });

  it("ends with a calm caught-up marker and keeps a refresh control for mouse and keyboard", async () => {
    const spy = vi.spyOn(feed, "homeTimeline").mockResolvedValue({ items: mockDb().timeline.slice(0, 2), feed_linked: true, next_max_id: null });
    const user = userEvent.setup();
    render(<HomePage />);
    await screen.findAllByRole("article");
    expect(screen.getByText("You're all caught up")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refresh the feed" }));
    await vi.waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
  });

  it("each tab has its own empty state with two useful actions", async () => {
    vi.spyOn(feed, "homeTimeline").mockResolvedValue({ items: [], feed_linked: true });
    const user = userEvent.setup();
    render(<HomePage />);
    const quiet = (await screen.findByText("Your feed is quiet")).parentElement!;
    expect(within(quiet).getByRole("link", { name: "Discover people" })).toHaveAttribute("href", "/discover");
    // (the phone Fab with the same name is in the DOM too, hidden by CSS above 860px)
    expect(within(quiet).getByRole("button", { name: "Write a post" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Saved" }));
    expect(await screen.findByText("No saved posts yet")).toBeInTheDocument();
    expect(screen.getByText(/Only you see what you save/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Browse Following" }));
    expect(screen.getByRole("tab", { name: "Following" })).toHaveAttribute("aria-selected", "true");
  });

  it("a failed load shows an error with a retry", async () => {
    const spy = vi.spyOn(feed, "homeTimeline").mockRejectedValueOnce(new Error("Agora had a problem."));
    const user = userEvent.setup();
    render(<HomePage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Agora had a problem.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findAllByRole("article")).not.toHaveLength(0);
    expect(spy).toHaveBeenCalledTimes(2);
  });
});

describe("Home on a phone", () => {
  it("writes in a sheet from the Fab: the draft survives closing it, Post waits for text, the new post lands on top", async () => {
    phone(true);
    const user = userEvent.setup();
    render(<><HomePage /><Toaster /></>);
    await screen.findAllByRole("article");
    expect(screen.queryByLabelText("Your post")).toBeNull();  // the feed starts right under the tabs
    await user.click(screen.getByRole("button", { name: "Write a post" }));
    let sheet = await screen.findByRole("dialog", { name: "Write a post" });
    expect(within(sheet).getByRole("button", { name: "Post" })).toBeDisabled();
    expect(within(sheet).getByLabelText("Who can see this")).toBeInTheDocument();
    expect(within(sheet).getByLabelText("Add photo")).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "Content warning" })).toBeInTheDocument();
    await user.type(within(sheet).getByLabelText("Your post"), "From my phone");
    await user.click(within(sheet).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Write a post" }));
    sheet = await screen.findByRole("dialog", { name: "Write a post" });
    expect(within(sheet).getByLabelText("Your post")).toHaveValue("From my phone");
    await user.click(within(sheet).getByRole("button", { name: "Post" }));
    expect(await screen.findByText("Posted to your feed.")).toBeInTheDocument();
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await screen.findAllByRole("article"))[0]).toHaveTextContent("From my phone");
    expect(mockDb().timeline[0]?.text).toBe("From my phone");
  });
});

describe("Conversation view", () => {
  it("threads replies to replies under their parent", async () => {
    const user = userEvent.setup();
    params = { id: "a10" };  // a post with no replies yet
    render(<><PostPage /><Toaster /></>);
    await user.click(await screen.findByRole("button", { name: "Write a reply…" }));
    await user.type(within(await screen.findByRole("dialog")).getByLabelText("Your reply"), "First reply");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reply" }));
    const replies = await screen.findByRole("region", { name: "Replies" });
    const first = await within(replies).findByRole("article");
    const replyBtn = within(first).getByRole("button", { name: "Reply" });
    expect(replyBtn).not.toHaveAttribute("aria-describedby");  // no replies yet: no count to read
    await user.click(replyBtn);
    await user.type(within(await screen.findByRole("dialog")).getByLabelText("Your reply"), "A reply to the reply");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reply" }));
    // The page reloads the thread after a reply from the nested card's onReplied.
    const nested = await within(replies).findByText("A reply to the reply");
    expect(nested.closest("ul")).toHaveClass("thr-nested");
  });
});
