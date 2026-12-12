import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { feed } from "@/lib/api/feed";
import { profile } from "@/lib/api/profile";
import { clearToasts, Toaster } from "@/components/kit";
import { FollowButton } from "../FollowButton";
import { ProfilePosts } from "../ProfilePosts";
import { ProfileActions } from "../ProfileActions";
import { ProfileView, linkLabel } from "../../ProfileView";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/profile/u_lin", useSearchParams: () => new URLSearchParams(), useParams: () => ({}) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { vi.restoreAllMocks(); clearToasts(); });

describe("FollowButton", () => {
  it("reads the follow state, follows at once and offers Undo after unfollowing", async () => {
    const user = userEvent.setup();
    render(<><Toaster /><FollowButton userId="u_sofia" name="Sofía" /></>);
    await user.click(await screen.findByRole("button", { name: "Follow" }));
    expect(screen.getByRole("button", { name: "Following" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(async () => expect((await feed.followState("u_sofia")).following).toBe(true));
    await user.click(screen.getByRole("button", { name: "Following" }));
    expect(await screen.findByText("You unfollowed Sofía.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(async () => expect((await feed.followState("u_sofia")).following).toBe(true));
  });

  it("rolls back and says why when the server refuses", async () => {
    vi.spyOn(feed, "follow").mockRejectedValue(new Error("Your feed needs reconnecting."));
    const user = userEvent.setup();
    render(<><Toaster /><FollowButton userId="u_sofia" name="Sofía" /></>);
    await user.click(await screen.findByRole("button", { name: "Follow" }));
    expect(await screen.findByText("Your feed needs reconnecting.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Follow" })).toHaveAttribute("aria-pressed", "false");
  });
});

describe("ProfilePosts", () => {
  it("lists a member's posts with the feed's post card", async () => {
    render(<ProfilePosts userId="u_lin" own={false} name="Lin" />);
    expect(await screen.findByText(/IMEX scheme/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Posts/ })).toBeInTheDocument();
  });

  it("pages with next_max_id and stops at the end", async () => {
    const one = { id: "p1", created_at: new Date().toISOString(), text: "First page post", author: { user_id: "u_lin", display_name: "Lin" } };
    const two = { ...one, id: "p2", text: "Second page post" };
    const spy = vi.spyOn(profile, "posts")
      .mockResolvedValueOnce({ items: [one] as never, feed_linked: true, muted: false, next_max_id: "p1" })
      .mockResolvedValueOnce({ items: [two] as never, feed_linked: true, muted: false, next_max_id: null });
    const user = userEvent.setup();
    render(<ProfilePosts userId="u_lin" own={false} name="Lin" />);
    expect(await screen.findByText("First page post")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Load more posts" }));
    expect(await screen.findByText("Second page post")).toBeInTheDocument();
    expect(spy).toHaveBeenLastCalledWith("u_lin", { limit: 20, maxId: "p1" });
    expect(screen.queryByRole("button", { name: "Load more posts" })).toBeNull();
  });

  it("says so when you muted them, and shows an empty state with no posts", async () => {
    vi.spyOn(profile, "posts").mockResolvedValueOnce({ items: [], feed_linked: true, muted: true, next_max_id: null });
    const { unmount } = render(<ProfilePosts userId="u_lin" own={false} name="Lin" />);
    expect(await screen.findByText("You muted Lin")).toBeInTheDocument();
    unmount();
    vi.spyOn(profile, "posts").mockResolvedValueOnce({ items: [], feed_linked: true, muted: false, next_max_id: null });
    render(<ProfilePosts userId="u_lin" own={false} name="Lin" />);
    expect(await screen.findByText("No posts yet")).toBeInTheDocument();
  });
});

describe("someone else's profile", () => {
  it("shows Connected as a status, Message as the main button, and Follow", async () => {
    render(<ProfileActions userId="u_lin" name="Lin" />);
    expect(await screen.findByText("Connected")).not.toHaveAttribute("role", "button");
    expect(screen.queryByRole("button", { name: "Connected" })).toBeNull();
    expect(await screen.findByRole("link", { name: "Message" })).toHaveClass("btn-primary");
    expect(await screen.findByRole("button", { name: /^Follow/ })).toBeInTheDocument();
  });

  it("labels links and goals the way people write them (N20, N21)", () => {
    expect(linkLabel("orcid")).toBe("ORCID");
    expect(linkLabel("homepage")).toBe("Website");
    const p = { user_id: "u1", display_name: "Ada", bio: "", fields: [], methods: [], topics: [], goals: ["co-author"], career_stage: null,
      open_questions: [], languages: [], links: { orcid: "https://orcid.org/0000-0002-1825-0097" }, visibility: {} };
    render(<ProfileView p={p as never} works={[]} />);
    expect(screen.getByRole("link", { name: "ORCID" })).toBeInTheDocument();
    expect(screen.getByText("Co-author")).toBeInTheDocument();
  });

  it("your own empty Papers section leads to the import in Settings (M12)", () => {
    const p = { user_id: "u1", display_name: "Ada", bio: "", fields: [], methods: [], topics: [], goals: [], career_stage: null,
      open_questions: [], languages: [], links: {}, visibility: {} };
    render(<ProfileView p={p as never} own works={[]} />);
    expect(screen.getByRole("link", { name: "Import from ORCID or OpenAlex" })).toHaveAttribute("href", "/settings/papers");
  });
});
