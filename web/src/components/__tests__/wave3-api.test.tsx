// Wave 3: the web adopts the backend changes (picture visibility, feed reconnect, reputation export re-auth,
// community edits waiting for staff, people search resting, the admin delivery-problems card).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFeedReconnect } from "@/lib/api/mock/feedlink";
import { avatars } from "@/lib/api/avatars";
import { feed } from "@/lib/api/feed";
import { reputation } from "@/lib/api/reputation";
import { questions } from "@/lib/api/questions";
import { search } from "@/lib/api/search";
import { devSession, resetSessionStoreForTests, setSession } from "@/lib/auth/session";
import { resetFeedReconnect } from "@/lib/feed/reconnect";
import { clearQueryCache } from "@/lib/queryCache";
import { Toaster, clearToasts } from "../kit";
import { PhotoVisibilityControl } from "../avatar/PhotoVisibility";
import { FeedLinkCard, FeedReconnectPrompt } from "../FeedLink";
import { ReputationSettingsSection } from "../Reputation";
import { DeliveryProblems } from "../staff/DeliveryProblems";
import { SearchResultsView } from "../search/SearchResults";
import CommunityReviewPage from "@/app/(app)/questions/review/page";
import ManageCommunityPage from "@/app/(app)/questions/communities/[slug]/page";
import { chooseOption } from "@/test/select";

const nav = { slug: "replication" };
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/x", useSearchParams: () => new URLSearchParams(),
  useParams: () => nav,
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

beforeEach(() => { setMockMode(true); resetMock(); resetSessionStoreForTests(); setSession(devSession("u_ada")); resetFeedReconnect(); clearQueryCache(); });
afterEach(() => { clearToasts(); vi.restoreAllMocks(); });

describe("profile picture visibility", () => {
  it("shows the current level with the shared control, explains the default and saves optimistically", async () => {
    const user = userEvent.setup();
    render(<><Toaster /><PhotoVisibilityControl userId="u_ada" /></>);
    const select = await screen.findByRole("combobox", { name: "Who can see your picture" });
    expect(select).toHaveValue("matches");
    expect(screen.getByText(/New pictures are visible to your connections only until you change this/)).toBeInTheDocument();
    await chooseOption(select, "public", user);
    expect(select).toHaveValue("public");
    expect((await avatars.photoVisibility()).photo_visibility).toBe("public");
    await user.click(screen.getByRole("button", { name: /What the levels mean/ }));
    const sheet = await screen.findByRole("dialog", { name: "Who can see this" });
    expect(sheet).toHaveTextContent(/followers who are not connections still see your built avatar/);
  });

  it("rolls back and says why when the server refuses", async () => {
    vi.spyOn(avatars, "setPhotoVisibility").mockRejectedValue(new ApiError(429, "Too many changes. Wait a moment."));
    const user = userEvent.setup();
    render(<><Toaster /><PhotoVisibilityControl userId="u_ada" /></>);
    const select = await screen.findByRole("combobox", { name: "Who can see your picture" });
    await chooseOption(select, "private", user);
    expect(await screen.findByText("Too many changes. Wait a moment.")).toBeInTheDocument();
    expect(select).toHaveValue("matches");
  });
});

describe("feed reconnect", () => {
  it("reads come back empty with feed_linked false and the card asks to reconnect, calmly", async () => {
    setMockFeedReconnect(true);
    expect(await feed.homeTimeline()).toEqual({ items: [], feed_linked: false });
    render(<FeedLinkCard unavailable />);
    expect(await screen.findByRole("heading", { name: "Reconnect your feed" })).toBeInTheDocument();
    expect(screen.getByText(/Nothing is lost/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Reconnect your feed" })).toBeEnabled();
  });

  it("a refused write opens the reconnect step in a sheet instead of an error page", async () => {
    setMockFeedReconnect(true);
    render(<FeedReconnectPrompt />);
    const e = await feed.like("st_1", true).catch((x: unknown) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect((e as ApiError).status).toBe(409);
    const sheet = await screen.findByRole("dialog", { name: "Your feed needs reconnecting" });
    expect(await within(sheet).findByRole("button", { name: "Reconnect your feed" })).toBeInTheDocument();
  });
});

describe("reputation export", () => {
  it("routes a 401 reauth_required into the sign-in-again step", async () => {
    vi.spyOn(reputation, "exportMine").mockRejectedValue(new ApiError(401, "Sign in again", { code: "reauth_required", message: "x" }));
    const user = userEvent.setup();
    render(<ReputationSettingsSection />);
    await user.click(await screen.findByRole("button", { name: "Download my reputation data" }));
    expect(await screen.findByText(/please sign in again, then repeat this/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in again" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("button", { name: "Sign in again" })).toBeNull();
  });
});

describe("community edits wait for staff", () => {
  it("the admin page shows the waiting state after saving an approved community", async () => {
    const user = userEvent.setup();
    render(<><Toaster /><ManageCommunityPage /></>);
    const desc = await screen.findByLabelText("What it is for");
    await user.clear(desc);
    await user.type(desc, "Replication help, with worked examples.");
    await user.click(screen.getByRole("button", { name: "Send for review" }));
    expect(await screen.findByRole("heading", { name: "Changes waiting for Agora staff review" })).toBeInTheDocument();
    const live = await questions.community("replication");
    expect(live.description).toBe("When results don't replicate: methods, people and next steps.");
    expect(live.pending_edit?.description).toBe("Replication help, with worked examples.");
  });

  it("staff see an Edits tab and accept a change", async () => {
    setSession(devSession("u_mod:moderator"));
    const review = vi.spyOn(questions, "reviewCommunityEdit");
    const user = userEvent.setup();
    render(<><Toaster /><CommunityReviewPage /></>);
    await user.click(await screen.findByRole("tab", { name: "Edits" }));
    const card = await screen.findByRole("article", { name: "Edit to a/julia-numerics" });
    expect(card).toHaveTextContent(/Solvers, stiffness, autodiff and performance in Julia./);
    await user.click(within(card).getByRole("button", { name: "Accept change" }));
    await waitFor(() => expect(review).toHaveBeenCalledWith("julia-numerics", true, ""));
    expect((await questions.community("julia-numerics")).description).toBe("Solvers, stiffness, autodiff and performance in Julia.");
  });
});

describe("people search resting", () => {
  it("a 429 for people becomes a quiet row, not an error", async () => {
    const r = await search.queryQuietly("busy bee", "people");
    expect(r.results).toEqual([]);
    render(<SearchResultsView data={r} onShowType={() => {}} onRetry={() => {}} />);
    expect(screen.getByRole("status")).toHaveTextContent("People search is resting, try again in a minute.");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("type all lists people under unavailable: the row shows next to the other results", async () => {
    const r = await search.queryQuietly("busy plankton", "all");
    expect(r.unavailable.people).toBeTruthy();
    render(<SearchResultsView data={r} onShowType={() => {}} />);
    expect(screen.getByText("People search is resting, try again in a minute.")).toBeInTheDocument();
  });

  it("other failures still throw", async () => {
    await expect(search.queryQuietly("error", "all")).rejects.toBeInstanceOf(ApiError);
  });
});

describe("staff delivery problems", () => {
  it("admins see counts by kind with money kinds held for manual review", async () => {
    setSession(devSession("u_ada:admin"));
    render(<DeliveryProblems />);
    const card = await screen.findByRole("region", { name: "Delivery problems" });
    expect(await within(card).findByText("payments.payout")).toBeInTheDocument();
    expect(within(card).getByText("held for manual review")).toBeInTheDocument();
    expect(within(card).getByText("can be retried")).toBeInTheDocument();
  });

  it("is hidden for moderators who are not admins", async () => {
    setSession(devSession("u_mod:moderator"));
    const { container } = render(<DeliveryProblems />);
    await new Promise((r) => setTimeout(r, 50));
    expect(container).toBeEmptyDOMElement();
  });
});
