// Moderation: a report about a whole that several people wrote in, and reports somebody has already taken.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ModerationPage from "@/app/(app)/moderation/page";
import { ReportContent } from "@/components/ReportContent";
import { moderation } from "@/lib/api/moderation";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { devSession, setSession } from "@/lib/auth/session";
import { axeViolations } from "@/test/axe";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/moderation", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); setSession(devSession("u_ada:moderator")); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

const base = { label: "Settle It record", state: "shown" as const, text: [{ name: "topic", text: "Does sleep help" }], author_id: "u_a", author_hidden: false, written_at: null };
const part = { target_id: "settleit:response:r1", label: "Response in Settle It", text: [{ name: "text", text: "You are a fraud" }], removed: false, author_id: "u_b", author_name: "Bo", author_hidden: false, written_at: null };

it("shows who wrote what inside a reported whole and points the report at one part", async () => {
  vi.spyOn(moderation, "reported").mockResolvedValue({ ...base, parts: [part, { ...part, target_id: "x:y:2", author_name: null, author_hidden: true, removed: true }] });
  const point = vi.spyOn(moderation, "pointAtPart");
  const { container } = render(<ModerationPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Read what was reported" }));
  await userEvent.click(await screen.findByText("2 parts written inside it"));
  const items = screen.getAllByRole("listitem", { name: "Response in Settle It" });
  expect(items[0]).toHaveTextContent("Bo");
  expect(items[1]).toHaveTextContent("written without a name · already removed");
  expect(within(items[1]!).queryByRole("button", { name: "It is about this" })).toBeNull();
  expect(await axeViolations(container)).toEqual([]);
  await userEvent.click(within(items[0]!).getByRole("button", { name: "It is about this" }));
  await userEvent.click(within(items[0]!).getByRole("button", { name: "Yes, this part" }));
  expect(point).toHaveBeenCalledWith("rep1", "settleit:response:r1");
});

it("keeps a report in the list after somebody took it", async () => {
  await moderation.assign("rep1");
  const { unmount } = render(<ModerationPage />);
  expect(await screen.findByText(/Taken by/)).toBeInTheDocument();
  unmount();
});

it("reports an AI agent by its member id, whichever kind of agent it is", async () => {
  const send = vi.spyOn(moderation, "report");
  render(<ReportContent surface="agents:agent" agent id="u_bot" what="this AI agent" />);
  await userEvent.click(screen.getByRole("button", { name: "Report this AI agent" }));
  await userEvent.click(screen.getByRole("button", { name: "Spam" }));
  expect(send).toHaveBeenCalledWith(expect.objectContaining({ kind: "agent", target_id: "u_bot", reason: "spam" }));
});
