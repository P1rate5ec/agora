// "How is Agora working for you?" in Settings > Help: optional, one rating, one comment, answered in the support queue.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { support, SUPPORT_CATEGORIES } from "@/lib/api/support";
import { axeViolations } from "@/test/axe";
import { FeedbackCard } from "../FeedbackCard";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });
const user = userEvent.setup();

describe("FeedbackCard", () => {
  it("needs a rating, not a comment, and lands in the staff queue under its own topic", async () => {
    const onSent = vi.fn();
    const { container } = render(<FeedbackCard onSent={onSent} />);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Send feedback" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a rating first.");
    await user.click(screen.getByRole("radio", { name: "Well" }));
    await user.click(screen.getByRole("button", { name: "Send feedback" }));
    expect(await screen.findByText(/Thank you/)).toBeInTheDocument();
    expect(onSent).toHaveBeenCalledOnce();
    const queue = await support.queue("open", "feedback");
    expect(queue.map((t) => t.subject)).toEqual(["How Agora is working: Well (4 of 5)"]);
    expect(SUPPORT_CATEGORIES as readonly string[]).not.toContain("feedback"); // not a topic of the contact form
  });

  it("keeps what was written when sending fails", async () => {
    vi.spyOn(support, "feedback").mockRejectedValue(new ApiError(0, "Could not reach Agora."));
    render(<FeedbackCard />);
    await user.click(screen.getByRole("radio", { name: "Badly" }));
    await user.type(screen.getByLabelText(/What works/), "Search is slow");
    await user.click(screen.getByRole("button", { name: "Send feedback" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Agora.");
    expect(screen.getByLabelText(/What works/)).toHaveValue("Search is slow");
  });
});
