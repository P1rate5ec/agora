import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockQuestions } from "@/lib/api/mock/questions";
import { clearQueryCache } from "@/lib/queryCache";
import { questions } from "@/lib/api/questions";
import { Body } from "../parts";
import QuestionsPage from "@/app/(app)/questions/page";
import QuestionPage from "@/app/(app)/questions/[id]/page";
import AskPage from "@/app/(app)/questions/ask/page";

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
  nav.push.mockReset();
  nav.replace.mockReset();
  nav.params = new URLSearchParams();
  nav.id = "q_bloom";
});

describe("Questions list", () => {
  it("shows Hot first by default, with communities, scores and answer counts", async () => {
    render(<QuestionsPage />);
    const list = await screen.findByRole("region", { name: "Questions" });
    const titles = within(list).getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titles[0]).toMatch(/replicate/); // 22 points two hours ago beats 14 points five hours ago
    expect(within(list).getAllByRole("link", { name: "a/ocean-color" }).length).toBeGreaterThan(0);
    expect(within(list).getByText("Anonymous member")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sort: Hot" })).toBeInTheDocument();
  });

  it("sort and scope controls write the URL (shareable, back button works)", async () => {
    const user = userEvent.setup();
    render(<QuestionsPage />);
    await screen.findByRole("region", { name: "Questions" });
    await user.click(screen.getByRole("button", { name: "Sort: Hot" }));
    await user.click(within(screen.getByRole("dialog", { name: "Sort questions" })).getByRole("radio", { name: "Top" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/questions?sort=top");
    await user.click(screen.getByRole("tab", { name: "Mine" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/questions?scope=mine");
  });

  it("voting from the list moves the score at once", async () => {
    const user = userEvent.setup();
    render(<QuestionsPage />);
    const card = (await screen.findByRole("heading", { name: /sensor drift/ })).closest("article")!;
    expect(within(card).getByLabelText("Score 14")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Upvote" }));
    expect(await within(card).findByLabelText("Score 15")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Upvote" })).toHaveAttribute("aria-pressed", "true");
    await user.click(within(card).getByRole("button", { name: "Downvote" }));
    expect(await within(card).findByLabelText("Score 13")).toBeInTheDocument();
  });

  it("My communities shows joined communities and profile fields, not the rest", async () => {
    nav.params = new URLSearchParams("scope=home");
    render(<QuestionsPage />);
    const list = await screen.findByRole("region", { name: "Questions" });
    const titles = within(list).getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");
    expect(titles.some((t) => /replicate/.test(t)) && titles.some((t) => /sensor drift/.test(t))).toBe(true);
    expect(titles.some((t) => /Julia/.test(t))).toBe(false);
  });
});

describe("Question thread", () => {
  it("renders nested replies and collapses a whole subtree from its thread line", async () => {
    const user = userEvent.setup();
    render(<QuestionPage />);
    expect(await screen.findByRole("heading", { level: 1, name: /sensor drift/ })).toBeInTheDocument();
    expect(screen.getByText("Two was enough for us, three is safer.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Collapse this answer and its replies" }));
    expect(screen.queryByText("Two was enough for us, three is safer.")).toBeNull();
    expect(screen.getByText(/2 replies hidden/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expand this answer and its replies" }));
    expect(screen.getByText("Two was enough for us, three is safer.")).toBeInTheDocument();
  });

  it("answers and replies appear in place, from a composer sheet", async () => {
    const user = userEvent.setup();
    render(<QuestionPage />);
    await user.click(await screen.findByRole("button", { name: /Write an answer/ }));
    const sheet = screen.getByRole("dialog", { name: "Your answer" });
    expect(within(sheet).getByText(/Moderators can still see it if the post is reported/)).toBeInTheDocument();
    await user.type(within(sheet).getByRole("textbox", { name: "Write an answer" }), "Use the overlap years.");
    await user.click(within(sheet).getByRole("button", { name: "Post answer" }));
    expect(screen.queryByRole("dialog")).toBeNull(); // closes at once: the answer is shown optimistically
    expect(await screen.findByText("Use the overlap years.")).toBeInTheDocument();
    const replyButtons = screen.getAllByRole("button", { name: "Reply" });
    await user.click(replyButtons[0]!);
    const box = screen.getByRole("textbox", { name: /Reply to this/ });
    await user.type(box, "Thanks!");
    await user.click(within(box.closest("form")!).getByRole("button", { name: "Reply" }));
    expect(await screen.findByText("Thanks!")).toBeInTheDocument();
  });

  it("the answer box is empty after posting, even when re-opened while the sheet is still closing", async () => {
    // A browser plays an exit animation, so the closing sheet stays mounted for a moment (jsdom has no Web Animations).
    const proto = Element.prototype as unknown as { animate?: unknown };
    const had = proto.animate;
    proto.animate = () => ({ addEventListener: () => {}, removeEventListener: () => {}, cancel: () => {} });
    document.documentElement.setAttribute("data-motion", "allow");
    try {
      const user = userEvent.setup();
      render(<QuestionPage />);
      await user.click(await screen.findByRole("button", { name: /Write an answer/ }));
      await user.type(screen.getByRole("textbox", { name: "Write an answer" }), "Use the overlap years.");
      await user.click(screen.getByRole("button", { name: "Post answer" }));
      // Posted once, shown once in the Answers region (the closing sheet's copy is inert and not in that region).
      expect(await within(screen.getByRole("region", { name: "Answers" })).findByText("Use the overlap years.")).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: /Write an answer/ }));
      const sheet = screen.getByRole("dialog", { name: "Your answer" });
      expect(within(sheet).getByRole("textbox", { name: "Write an answer" })).toHaveValue("");
    } finally {
      if (had) proto.animate = had; else delete proto.animate;
      document.documentElement.removeAttribute("data-motion");
    }
  });

  it("keeps an unposted answer when the sheet is closed and opened again", async () => {
    const user = userEvent.setup();
    render(<QuestionPage />);
    await user.click(await screen.findByRole("button", { name: /Write an answer/ }));
    await user.type(screen.getByRole("textbox", { name: "Write an answer" }), "Half an answer");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: /Write an answer/ }));
    expect(screen.getByRole("textbox", { name: "Write an answer" })).toHaveValue("Half an answer");
    await user.clear(screen.getByRole("textbox", { name: "Write an answer" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
  });

  it("shows the server's reason when answering is not allowed (rule for younger members)", async () => {
    setMockQuestions({ answerError: "you can't post in this thread" });
    const user = userEvent.setup();
    render(<QuestionPage />);
    await user.click(await screen.findByRole("button", { name: /Write an answer/ }));
    await user.type(screen.getByRole("textbox", { name: "Write an answer" }), "hello");
    await user.click(screen.getByRole("button", { name: "Post answer" }));
    // rolled back: the sheet reopens with the text kept and the server's reason
    expect(await screen.findByRole("alert")).toHaveTextContent("you can't post in this thread");
    expect(screen.getByRole("textbox", { name: "Write an answer" })).toHaveValue("hello");
    expect(screen.queryByText(/posting…/)).toBeNull();
  });

  it("the asker can accept an answer, which is pinned and marked", async () => {
    nav.id = "q_imex";
    render(<QuestionPage />);
    expect(await screen.findByText("Accepted answer")).toBeInTheDocument();
    expect(screen.getByText("Solved")).toBeInTheDocument();
  });

  it("reports go to the moderators without naming anyone", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(questions, "reportPost");
    render(<QuestionPage />);
    await screen.findByRole("heading", { level: 1 });
    await user.click(screen.getAllByRole("button", { name: /More actions for this answer/ })[0]!);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Report" }));
    await user.click(screen.getByRole("button", { name: "Send report" }));
    expect(spy).toHaveBeenCalledWith("p_bloom1", "spam", "");
    expect(await screen.findByRole("status")).toHaveTextContent(/Reported/);
  });
});

describe("Ask", () => {
  it("shows similar questions while typing, then posts and opens the new question", async () => {
    const user = userEvent.setup();
    render(<AskPage />);
    await user.type(await screen.findByLabelText("Question"), "Correcting sensor drift for bloom timing data?");
    expect(await screen.findByRole("complementary", { name: "Similar questions" }, { timeout: 2000 })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Add a research field"), "Oceanography{Enter}");
    await user.click(await screen.findByRole("button", { name: /Community/ }));
    await user.click(within(screen.getByRole("dialog", { name: "Post in" })).getByRole("radio", { name: /a\/replication/ }));
    expect(await screen.findByText(/Rules of a\/replication/)).toBeInTheDocument();
    await user.click(screen.getByRole("switch", { name: /Ask anonymously/ }));
    const spy = vi.spyOn(questions, "ask");
    await user.click(screen.getByRole("button", { name: "Post question" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith(expect.stringMatching(/^\/questions\/q_new/)));
    expect(spy.mock.calls[0]![0]).toMatchObject({ fields: ["Oceanography"], anonymous: true, audience: "members", community: "replication" });
  });
});

describe("Body", () => {
  it("renders text, never HTML, and fenced code as a code block", () => {
    const { container } = render(<Body text={"<img src=x onerror=alert(1)>\n```\nx = 1\n```\nafter"} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(container.querySelector("pre code")?.textContent).toBe("x = 1");
  });
});
