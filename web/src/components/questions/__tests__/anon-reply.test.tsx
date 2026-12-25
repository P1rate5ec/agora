// A member who is already unnamed on a thread stays unnamed unless they say otherwise, and can see which they are doing.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { clearQueryCache } from "@/lib/queryCache";
import { questions, type AnonStanding } from "@/lib/api/questions";
import { clearToasts } from "@/components/kit";
import QuestionPage from "@/app/(app)/questions/[id]/page";
import { choiceLine, IDENTIFYING_HINT, mayIdentify } from "../Composer";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/questions",
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "q_bloom" }),
}));

beforeEach(() => {
  setMockMode(true);
  resetMock();
  clearQueryCache();
});
afterEach(() => { vi.restoreAllMocks(); clearToasts(); });

async function openAnswer(standing: AnonStanding) {
  const real = await questions.get("q_bloom");
  vi.spyOn(questions, "get").mockResolvedValue({ ...real, reply_anonymous: standing });
  const user = userEvent.setup();
  render(<QuestionPage />);
  await user.click(await screen.findByRole("button", { name: /Write an answer/ }));
  return user;
}

describe("replying when you are unnamed on the thread", () => {
  it("starts anonymous for the anonymous asker and says so beside the button", async () => {
    const user = await openAnswer("asker");
    const toggle = screen.getByRole("switch", { name: /Post anonymously/ });
    expect(toggle).toBeChecked();
    expect(screen.getByText("Posting anonymously.")).toBeInTheDocument();
    await user.click(toggle);
    expect(screen.getByText("Posting with your name. This may show that you asked this.")).toBeInTheDocument();
  });

  it("sends the choice, and a failed post reopens with it", async () => {
    const user = await openAnswer("replied");
    const send = vi.spyOn(questions, "post").mockRejectedValue(new Error("offline"));
    await user.type(screen.getByRole("textbox", { name: "Write an answer" }), "thanks");
    await user.click(screen.getByRole("button", { name: "Post answer" }));
    expect(send.mock.calls[0]![1]).toMatchObject({ anonymous: true });
    await waitFor(() => expect(screen.getByRole("switch", { name: /Post anonymously/ })).toBeChecked());
  });

  it("keeps a switched-on choice through a failed post", async () => {
    const user = await openAnswer(null);
    vi.spyOn(questions, "post").mockRejectedValue(new Error("offline"));
    await user.click(screen.getByRole("switch", { name: /Post anonymously/ }));
    await user.type(screen.getByRole("textbox", { name: "Write an answer" }), "thanks");
    await user.click(screen.getByRole("button", { name: "Post answer" }));
    await waitFor(() => expect(screen.getByRole("switch", { name: /Post anonymously/ })).toBeChecked());
  });

  it("is off, with no extra line, for everyone else", async () => {
    await openAnswer(null);
    expect(screen.getByRole("switch", { name: /Post anonymously/ })).not.toBeChecked();
    expect(screen.queryByText(/Posting/)).not.toBeInTheDocument();
    expect(choiceLine(null, true)).toBeNull();
  });

  it("warns when an anonymous draft carries a link or an e-mail address", async () => {
    const user = await openAnswer("asker");
    await user.type(screen.getByRole("textbox", { name: "Write an answer" }), "write to me@lab.example");
    expect(screen.getByText(IDENTIFYING_HINT)).toBeInTheDocument();
    expect(mayIdentify("see https://x.example")).toBe(true);
    expect(mayIdentify("the ratio was 3 @ 40 C")).toBe(false);
  });
});
