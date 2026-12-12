// Review C4: when the profile could not be read, onboarding fell back to "public" for every field and saved it.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock, mockDb } from "@/lib/api/mock/router";
import { profile } from "@/lib/api/profile";
import { setSession, devSession } from "@/lib/auth/session";
import { Onboarding } from "../Onboarding";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/onboarding", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); setSession(devSession("u_ada")); });
afterEach(() => { vi.restoreAllMocks(); });

it("a failed profile read shows an error with retry and saves nothing", async () => {
  const me = vi.spyOn(profile, "me").mockRejectedValueOnce(new Error("Agora had a problem."));
  const save = vi.spyOn(profile, "saveChapter");
  const user = userEvent.setup();
  render(<Onboarding onDone={() => undefined} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Agora had a problem.");
  expect(screen.queryByLabelText("Short bio")).toBeNull();
  expect(screen.queryAllByRole("combobox")).toHaveLength(0);
  expect(screen.getByRole("button", { name: "Save and continue" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "I'll finish this later" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: "Save and continue" })).toBeEnabled();
  expect(screen.getByLabelText("Short bio")).toBeInTheDocument();
  expect(me).toHaveBeenCalledTimes(2);
  expect(save).not.toHaveBeenCalled();
});

it("a field the server leaves out defaults to Matches, never Public", async () => {
  mockDb().onboarding.chapters = { you: { saved_at: "x", skipped: false }, intent: { saved_at: "x", skipped: false } };
  const real = await profile.me();
  vi.spyOn(profile, "me").mockResolvedValue({ ...real, visibility: {} });
  const save = vi.spyOn(profile, "saveChapter").mockResolvedValue(undefined as never);
  const user = userEvent.setup();
  render(<Onboarding onDone={() => undefined} />);
  await screen.findByRole("heading", { name: "Privacy and papers" });
  await user.click(screen.getByRole("button", { name: "Finish" }));
  await vi.waitFor(() => expect(save).toHaveBeenCalled());
  const vis = (save.mock.calls[0]![1] as { visibility: Record<string, string> }).visibility;
  expect(Object.values(vis).length).toBeGreaterThan(0);
  expect(Object.values(vis).every((v) => v === "matches")).toBe(true);
});
