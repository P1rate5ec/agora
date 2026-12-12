import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockQuestions } from "@/lib/api/mock/questions";
import { clearQueryCache } from "@/lib/queryCache";
import { questions } from "@/lib/api/questions";
import { clearToasts, Toaster } from "@/components/kit";
import QuestionsPage from "@/app/(app)/questions/page";
import QuestionPage from "@/app/(app)/questions/[id]/page";
import CommunitiesPage from "@/app/(app)/questions/communities/page";
import CommunityReviewPage from "@/app/(app)/questions/review/page";

const nav = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), params: new URLSearchParams(), id: "q_bloom" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: nav.push, replace: nav.replace }),
  usePathname: () => "/questions",
  useSearchParams: () => nav.params,
  useParams: () => ({ id: nav.id }),
}));

beforeEach(() => {
  setMockMode(true);
  resetMock();
  clearQueryCache();
  nav.replace.mockReset();
  nav.params = new URLSearchParams();
  nav.id = "q_bloom";
});
afterEach(() => clearToasts());

describe("forum list states", () => {
  it("a failed vote rolls back and says so in a toast", async () => {
    setMockQuestions({ voteError: "votes are paused" });
    const user = userEvent.setup();
    render(<><QuestionsPage /><Toaster /></>);
    const card = (await screen.findByRole("heading", { name: /sensor drift/ })).closest("article")!;
    await user.click(within(card).getByRole("button", { name: "Upvote" }));
    expect(await screen.findByText("votes are paused")).toBeInTheDocument();
    expect(within(card).getByLabelText("Score 14")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Upvote" })).toHaveAttribute("aria-pressed", "false");
  });

  it("shows an error with a retry, not a blank list", async () => {
    setMockQuestions({ listError: "the forum is resting" });
    const user = userEvent.setup();
    render(<QuestionsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("the forum is resting");
    setMockQuestions({});
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "Questions" })).toBeInTheDocument();
  });

  it("each scope has its own empty state with a way forward", async () => {
    nav.params = new URLSearchParams("scope=following");
    render(<QuestionsPage />);
    expect(await screen.findByText("You follow no questions yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Browse all questions" })).toHaveAttribute("href", "/questions");
  });

  it("Top adds a time-window chip that opens a sheet", async () => {
    nav.params = new URLSearchParams("sort=top");
    const user = userEvent.setup();
    render(<QuestionsPage />);
    await user.click(await screen.findByRole("button", { name: "Time window: This week" }));
    await user.click(within(screen.getByRole("dialog", { name: "Time window" })).getByRole("radio", { name: "This month" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/questions?sort=top&t=month");
  });

  it("search starts as an icon and expands into a field", async () => {
    const user = userEvent.setup();
    render(<QuestionsPage />);
    await screen.findByRole("region", { name: "Questions" });
    expect(screen.queryByRole("searchbox", { name: "Search questions" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Search questions" }));
    await user.type(screen.getByRole("searchbox", { name: "Search questions" }), "drift{Enter}");
    expect(nav.replace).toHaveBeenLastCalledWith("/questions?q=drift");
  });
});

describe("anonymity", () => {
  it("an anonymous question carries no trace of its author in the page", async () => {
    nav.id = "q_anon";
    const { container } = render(<QuestionPage />);
    await screen.findByRole("heading", { level: 1 });
    const html = container.ownerDocument.body.innerHTML;
    expect(html).not.toContain("u_sofia");
    expect(html).not.toContain("Sofía");
    expect(screen.getByText("Anonymous member")).toBeInTheDocument();
    expect(container.querySelector('a[href^="/profile"]')).toBeNull();
  });
  it("the list does not either", async () => {
    const { container } = render(<QuestionsPage />);
    await screen.findByRole("region", { name: "Questions" });
    expect(container.innerHTML).not.toContain("u_sofia");
  });
});

describe("deep threads", () => {
  it("a long branch continues on its own, with a way back", async () => {
    nav.id = "q_imex";
    const user = userEvent.setup();
    render(<QuestionPage />);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByText("Glad it helped.")).toBeNull();
    await user.click(screen.getByRole("button", { name: /Continue this thread/ }));
    expect(screen.getByText("Glad it helped.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Back to the full thread/ }));
    expect(screen.getByText("Use KenCarp4 from OrdinaryDiffEq with the reaction term as the stiff part.")).toBeInTheDocument();
  });
  it("the accepted answer is marked and pinned first", async () => {
    nav.id = "q_imex";
    render(<QuestionPage />);
    const badge = await screen.findByText("Accepted answer");
    expect(badge.closest("li")).toHaveClass("q-accepted");
  });
});

describe("communities directory", () => {
  it("filters by search and joins optimistically", async () => {
    const user = userEvent.setup();
    const join = vi.spyOn(questions, "join");
    render(<CommunitiesPage />);
    await screen.findByRole("region", { name: "Your communities" });
    await user.type(screen.getByRole("searchbox", { name: "Find a community" }), "julia");
    expect(screen.queryByText("a/ocean-color")).toBeNull();
    const btn = screen.getByRole("button", { name: "Join a/julia-numerics" });
    await user.click(btn);
    expect(join).toHaveBeenCalledWith("julia-numerics", true);
    await waitFor(() => expect(screen.getByRole("button", { name: "Joined a/julia-numerics" })).toBeInTheDocument());
  });
  it("says so when nothing matches", async () => {
    const user = userEvent.setup();
    render(<CommunitiesPage />);
    await screen.findByRole("region", { name: "Your communities" });
    await user.type(screen.getByRole("searchbox", { name: "Find a community" }), "zzzz");
    expect(screen.getByText("No community matches")).toBeInTheDocument();
  });
});

describe("staff review", () => {
  it("rejecting asks for confirmation first", async () => {
    const user = userEvent.setup();
    await questions.requestCommunity({ slug: "kelp-lab", name: "Kelp lab", description: "", rules: "", fields: [] });
    const spy = vi.spyOn(questions, "reviewCommunity");
    render(<CommunityReviewPage />);
    const card = await screen.findByRole("article", { name: "a/kelp-lab" });
    await user.click(within(card).getByRole("button", { name: "Reject" }));
    expect(spy).not.toHaveBeenCalled();
    await user.click(within(card).getByRole("button", { name: "Reject" }));
    expect(spy).toHaveBeenCalledWith("kelp-lab", false, "");
  });
});
