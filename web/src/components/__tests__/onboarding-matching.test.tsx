// The optional matching part of onboarding: only when the server offers the questions, and always skippable.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { matching } from "@/lib/api/matching";
import { resetMock, mockDb } from "@/lib/api/mock/router";
import { profile } from "@/lib/api/profile";
import { clearQueryCache } from "@/lib/queryCache";
import { setSession, devSession } from "@/lib/auth/session";
import { Onboarding } from "../Onboarding";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/onboarding", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); clearQueryCache(); setSession(devSession("u_ada")); });
afterEach(() => { vi.restoreAllMocks(); });

const ON = { enabled: true, offers: [], wants: [], limits: { items: 8, length: 80 } };
const PART = "Matching questions (optional)";
const steps = () => within(screen.getByRole("navigation", { name: "Onboarding parts" })).getAllByRole("listitem");

async function toMatchPart(user: ReturnType<typeof userEvent.setup>) {
  render(<Onboarding onDone={() => undefined} />);
  await screen.findByLabelText("Short bio");
  await waitFor(() => expect(steps()).toHaveLength(4));
  await user.click(within(steps()[1]!).getByRole("button"));
  await screen.findByRole("heading", { name: "What you are looking for" });
  await user.click(screen.getByRole("button", { name: "Save and continue" }));
  await screen.findByRole("heading", { name: PART });
}

it.each(["off", "failing"])("has the usual three parts while the questions are %s", async (how) => {
  if (how === "failing") vi.spyOn(matching, "answers").mockRejectedValue(new ApiError(500, "Answers are down."));
  render(<Onboarding onDone={() => undefined} />);
  await screen.findByLabelText("Short bio");
  await act(async () => {});
  expect(steps()).toHaveLength(3);
  expect(screen.queryByText("Answers are down.")).toBeNull();
});

it("can be skipped, or passed without an answer, and then saves nothing", async () => {
  vi.spyOn(matching, "answers").mockResolvedValue(ON);
  const save = vi.spyOn(matching, "saveAnswers");
  const chapters = vi.spyOn(profile, "saveChapter");
  const user = userEvent.setup();
  await toMatchPart(user);
  await user.type(screen.getByLabelText("What are you looking for?"), "beam time");
  await user.click(screen.getByRole("button", { name: "Skip this part" }));
  await screen.findByRole("heading", { name: "Privacy and papers" });
  expect(screen.queryByRole("button", { name: "Skip this part" })).toBeNull();
  expect(save).not.toHaveBeenCalled();
  expect(chapters.mock.calls.map((c) => c[0])).not.toContain("match"); // the server's own parts stay three
});

it("passes on without an answer", async () => {
  vi.spyOn(matching, "answers").mockResolvedValue(ON);
  const save = vi.spyOn(matching, "saveAnswers");
  const user = userEvent.setup();
  await toMatchPart(user);
  await user.click(screen.getByRole("button", { name: "Save and continue" }));
  await screen.findByRole("heading", { name: "Privacy and papers" });
  expect(save).not.toHaveBeenCalled();
});

it("saves the answers, private by default, and keeps the member here when that fails", async () => {
  vi.spyOn(matching, "answers").mockResolvedValue(ON);
  const save = vi.spyOn(matching, "saveAnswers").mockRejectedValueOnce(new ApiError(400, "this text is not allowed")).mockResolvedValue(ON);
  const user = userEvent.setup();
  await toMatchPart(user);
  await user.type(screen.getByLabelText("What could you help someone with?"), "mass spectrometry");
  await user.click(screen.getByRole("button", { name: "Save and continue" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("this text is not allowed");
  expect(screen.getByLabelText("What could you help someone with?")).toHaveValue("mass spectrometry");
  await user.click(screen.getByRole("button", { name: "Save and continue" }));
  await screen.findByRole("heading", { name: "Privacy and papers" });
  expect(save).toHaveBeenLastCalledWith({ offers: ["mass spectrometry"], wants: [], importance: {}, distance: 3,
    levels: { offers: "matching", wants: "matching", importance: "matching", distance: "matching" } });
  expect(mockDb().onboarding.chapters).toHaveProperty("intent");
});
