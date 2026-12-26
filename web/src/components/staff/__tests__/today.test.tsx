// The staff day on one screen: what waits and since when, what one person cannot finish, and which safeguards are off.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { Today } from "../Today";
import { launch, type TodayView } from "@/lib/api/launch";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });
const clear: TodayView = { checked_at: new Date().toISOString(), queues: [{ key: "reports", label: "Reports", count: 0, oldest_at: null, late: false, href: "/moderation" }],
  urgent: 0, features: [], second_person: [], staff: 2, report_hours: 24, safeguards: { freeze: true, evidence: true, pictures: true } };

it("shows waiting queues with age and what is overdue, and leaves empty ones out", async () => {
  render(<Today />);
  const queues = await screen.findByRole("list", { name: "Queues" });
  const [first] = within(queues).getAllByRole("listitem");
  expect(first).toHaveTextContent("Reports");
  expect(first).toHaveTextContent("Overdue");
  expect(first).toHaveTextContent("Oldest:");
  expect(within(queues).queryByText("Support messages")).toBeNull();
  expect(within(queues).getByRole("link", { name: "Open appeals" })).toHaveAttribute("href", "/moderation?tab=appeals");
});

it("tells a founder working alone what cannot be finished and what still works", async () => {
  render(<Today />);
  expect(await screen.findByText("Suspension proposed")).toBeInTheDocument();
  expect(screen.getByText(/You are the only staff member/)).toHaveTextContent("remove content and warn");
  expect(screen.getByText("Safeguards that are off")).toBeInTheDocument();
});

it("puts urgent reports first and says when everything is done", async () => {
  vi.spyOn(launch, "today").mockResolvedValue({ ...clear, urgent: 2 });
  const { unmount } = render(<Today />);
  expect(await screen.findByRole("alert")).toHaveTextContent("2 urgent reports.");
  unmount();
  vi.spyOn(launch, "today").mockResolvedValue(clear);
  render(<Today />);
  expect(await screen.findByText(/You are done for today/)).toBeInTheDocument();
  expect(screen.queryByText("Safeguards that are off")).toBeNull();
});
