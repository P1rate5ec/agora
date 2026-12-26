/** Second Opinion screens: ask, follow, help, expert profile; hidden while the module is off. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFeatures } from "@/lib/api/mock/features";
import { devSession, setSession } from "@/lib/auth/session";
import { clearToasts } from "@/components/kit";
import { secondopinion } from "@/lib/api/secondopinion";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { Detail } from "@/components/secondopinion/Detail";
import { ExpertProfile } from "@/components/secondopinion/ExpertProfile";
import SecondOpinionPage from "@/app/(app)/second-opinion/page";
import { axeViolations } from "@/test/axe";

let query = "";
const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace }), usePathname: () => "/second-opinion", useSearchParams: () => new URLSearchParams(query) }));

beforeEach(() => {
  setMockMode(true);
  resetMock();
  setSession(devSession("u_ada"));
  setMockFeatures({ secondopinion: "ga" });
  clearToasts();
  query = "";
});

describe("Second opinion", () => {
  it("shows no button while the feature is off", async () => {
    setMockFeatures({});
    const { container } = render(<SecondOpinionButton contextKind="paper_room" />);
    await new Promise((r) => setTimeout(r, 50));
    expect(container).toBeEmptyDOMElement();
  });

  it("lists my questions with plain states, and asks a new one with no price anywhere", async () => {
    const user = userEvent.setup();
    const { container } = render(<SecondOpinionPage />);
    expect(await screen.findByText("Answer ready")).toBeInTheDocument();
    expect(screen.getByText("No one was available")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Ask a question" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).not.toMatch(/price|\$|pay/i);
    await user.type(within(dialog).getByLabelText("Your question"), "Is my control right?");
    await user.click(within(dialog).getByRole("button", { name: "Send question" }));
    expect(await within(dialog).findByRole("link", { name: "Follow it" })).toBeInTheDocument();
  });

  it("requester reads the answer and accepts it", async () => {
    const user = userEvent.setup();
    const { container } = render(<Detail id="so_1" />);
    expect(await screen.findByRole("link", { name: "Lin Huang" })).toHaveAttribute("href", "/profile/u_lin");
    expect(screen.getByRole("list", { name: "Progress" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await user.click(within(screen.getByRole("group", { name: "Accept this answer?" })).getByRole("button", { name: "Accept" }));
    expect((await screen.findAllByText("Accepted")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Cancel question" })).not.toBeInTheDocument();
  });

  it("a rating keeps the name back unless the asker signs it", async () => {
    const helpful = vi.spyOn(secondopinion, "helpful");
    const user = userEvent.setup();
    const { unmount } = render(<Detail id="so_1" />);
    await user.click(await screen.findByRole("button", { name: "Yes, it helped" }));
    expect(helpful).toHaveBeenLastCalledWith("so_1", true, false, "");
    // The signed thank-you is kept by another feature: not offered while that one is off.
    expect(screen.queryByRole("switch", { name: "Thank them with my name" })).not.toBeInTheDocument();
    unmount();
    resetMock();
    setMockFeatures({ secondopinion: "ga", assists: "ga" });
    render(<Detail id="so_1" />);
    await user.click(await screen.findByRole("switch", { name: "Thank them with my name" }));
    await user.type(screen.getByLabelText("A few words (optional)"), "Saved my week");
    await user.click(screen.getByRole("button", { name: "Yes, it helped" }));
    expect(helpful).toHaveBeenLastCalledWith("so_1", true, true, "Saved my week");
  });

  it("a helper whose question was cancelled is told so, in the list and on the page", async () => {
    query = "tab=help";
    const user = userEvent.setup();
    const { container, unmount } = render(<SecondOpinionPage />);
    await user.click(await screen.findByText("Earlier"));
    expect(screen.getByRole("link", { name: "A question that was cancelled" })).toHaveAttribute("href", "/second-opinion/so_gone");
    expect(await axeViolations(container)).toEqual([]);
    unmount();
    render(<Detail id="so_gone" />);
    expect(await screen.findByText(/cancelled this question, so it is no longer shown/)).toBeInTheDocument();
  });

  it("an unanswered question ends honestly with next steps", async () => {
    render(<Detail id="so_2" />);
    expect(await screen.findByRole("heading", { name: "No one was available" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Write a Q&A post" })).toHaveAttribute("href", "/questions/ask");
    expect(screen.getByRole("button", { name: "Ask again" })).toBeInTheDocument();
  });

  it("a teammate must promise confidentiality, then answers", async () => {
    const user = userEvent.setup();
    render(<Detail id="so_ask" />);
    const take = await screen.findByRole("button", { name: "I’ll answer" });
    expect(take).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(take);
    await user.type(await screen.findByLabelText("Your answer"), "Check the stage clamp.");
    await user.click(screen.getByRole("button", { name: "Send answer" }));
    expect(await screen.findByRole("heading", { name: "Your answer" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send answer" })).not.toBeInTheDocument();
  });

  it("opts in as an expert and can leave", async () => {
    const user = userEvent.setup();
    const { container } = render(<ExpertProfile />);
    await user.type(await screen.findByLabelText("Your fields"), "microscopy, imaging");
    await user.click(screen.getByRole("button", { name: "Opt in" }));
    expect(await screen.findByRole("heading", { name: "Verified by your papers" })).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Taking questions" })).toBeChecked();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Stop being an expert" }));
    await user.click(screen.getByRole("button", { name: "Remove it" }));
    expect(await screen.findByRole("button", { name: "Opt in" })).toBeInTheDocument();
  });
});
