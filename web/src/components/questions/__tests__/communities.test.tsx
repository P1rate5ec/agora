import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { clearQueryCache } from "@/lib/queryCache";
import { questions } from "@/lib/api/questions";
import QuestionsPage from "@/app/(app)/questions/page";
import QuestionPage from "@/app/(app)/questions/[id]/page";
import RequestCommunityPage from "@/app/(app)/questions/communities/new/page";
import ManageCommunityPage from "@/app/(app)/questions/communities/[slug]/page";
import CommunityReviewPage from "@/app/(app)/questions/review/page";

const nav = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), params: new URLSearchParams(), id: "q_bloom", slug: "replication" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: nav.push, replace: nav.replace }),
  usePathname: () => "/questions",
  useSearchParams: () => nav.params,
  useParams: () => ({ id: nav.id, slug: nav.slug }),
}));

beforeEach(() => {
  setMockMode(true);
  resetMock();
  clearQueryCache();
  nav.params = new URLSearchParams();
  nav.id = "q_bloom";
  nav.slug = "replication";
});

describe("Communities", () => {
  it("a community page shows its header, rules and a working Join button", async () => {
    const user = userEvent.setup();
    nav.params = new URLSearchParams("c=julia-numerics");
    render(<QuestionsPage />);
    const head = await screen.findByRole("region", { name: "Julia numerics" });
    expect(within(head).getByText(/a\/julia-numerics · 2 members/)).toBeInTheDocument();
    await user.click(within(head).getByRole("button", { name: "Community rules" }));
    expect(within(screen.getByRole("dialog", { name: /Rules of a\/julia-numerics/ })).getByText(/Stay on topic/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close" }));
    const spy = vi.spyOn(questions, "join");
    await user.click(within(head).getByRole("button", { name: "Join" }));
    expect(spy).toHaveBeenCalledWith("julia-numerics", true);
    const list = await screen.findByRole("region", { name: "Questions" });
    expect(within(list).getAllByRole("heading", { level: 2 })).toHaveLength(1);
  });

  it("requesting a community says staff review it and lists it as waiting", async () => {
    const user = userEvent.setup();
    render(<RequestCommunityPage />);
    await user.type(screen.getByLabelText("Name"), "Kelp Lab");
    expect(screen.getByLabelText("Address")).toHaveValue("kelp-lab");
    await user.click(screen.getByRole("button", { name: "Send for review" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/waiting for review/);
    expect(await screen.findByText(/a\/kelp-lab/, { selector: "strong" })).toBeInTheDocument();
  });

  it("refuses a bad address before sending", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(questions, "requestCommunity");
    render(<RequestCommunityPage />);
    await user.type(screen.getByLabelText("Name"), "Kelp Lab");
    await user.clear(screen.getByLabelText("Address"));
    await user.type(screen.getByLabelText("Address"), "x");
    await user.click(screen.getByRole("button", { name: "Send for review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/3 to 40/);
    expect(spy).not.toHaveBeenCalled();
  });

  it("admins get Remove and Ban on posts in their community, sending only the post id", async () => {
    const user = userEvent.setup();
    nav.id = "q_anon"; // in a/replication, which the member runs
    render(<QuestionPage />);
    await screen.findByRole("heading", { level: 1 });
    const ban = vi.spyOn(questions, "ban");
    await user.click(screen.getByRole("button", { name: "More actions for this question" }));
    await user.click(screen.getByRole("button", { name: "Ban from a/replication" }));
    await user.type(screen.getByLabelText(/Reason/), "Repeated spam");
    await user.click(screen.getByRole("button", { name: "Ban" }));
    expect(ban).not.toHaveBeenCalled(); // a ban asks first
    await user.click(screen.getByRole("button", { name: "Yes, ban" }));
    expect(ban).toHaveBeenCalledWith("replication", "question", "q_anon", "Repeated spam");
    expect(await screen.findByText(/can no longer post in a\/replication/)).toBeInTheDocument();
  });

  it("members who are not admins get no admin tools", async () => {
    const user = userEvent.setup();
    render(<QuestionPage />); // q_bloom in a/ocean-color
    await screen.findByRole("heading", { level: 1 });
    await user.click(screen.getByRole("button", { name: "More actions for this question" }));
    expect(screen.getByRole("button", { name: "Report" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Ban from/ })).toBeNull();
    expect(screen.queryByRole("region", { name: /Admin tools/ })).toBeNull();
  });

  it("the manage page lists admins and bans", async () => {
    render(<ManageCommunityPage />);
    expect(await screen.findByRole("heading", { name: "Manage a/replication" })).toBeInTheDocument();
    expect(screen.getByText("You")).toBeInTheDocument();
    expect(screen.getByText(/Nobody is banned/)).toBeInTheDocument();
  });

  it("staff approve a waiting community", async () => {
    const user = userEvent.setup();
    await questions.requestCommunity({ slug: "kelp-lab", name: "Kelp lab", description: "", rules: "", fields: [] });
    render(<CommunityReviewPage />);
    const card = await screen.findByRole("article", { name: "a/kelp-lab" });
    const spy = vi.spyOn(questions, "reviewCommunity");
    await user.click(within(card).getByRole("button", { name: "Approve" }));
    expect(spy).toHaveBeenCalledWith("kelp-lab", true, "");
    await waitFor(() => expect(screen.queryByRole("article", { name: "a/kelp-lab" })).toBeNull());
  });
});
