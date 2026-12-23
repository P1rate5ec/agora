import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { matching } from "@/lib/api/matching";
import { resetMock } from "@/lib/api/mock/router";
import { clearToasts, Toaster } from "@/components/kit";
import { OverlapCard } from "../OverlapCard";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { vi.restoreAllMocks(); clearToasts(); });

const card = () => render(<><Toaster /><OverlapCard /></>);
const NAME = "Show suggested people what we have in common";

it("starts on, says what a card may name, and turns off at once", async () => {
  card();
  const box = await screen.findByRole("switch", { name: NAME });
  expect(box).toBeChecked();
  expect(screen.getByText(/never words you typed yourself/)).toBeInTheDocument();
  await userEvent.click(box);
  await screen.findByText("Saved. Match cards no longer name what you have in common.");
  expect(box).not.toBeChecked();
  expect(await matching.overlap()).toEqual({ enabled: true, shown: false });
});

it("goes back to the earlier choice when saving fails", async () => {
  vi.spyOn(matching, "setOverlap").mockRejectedValue(new ApiError(500, "Agora had a problem."));
  card();
  const box = await screen.findByRole("switch", { name: NAME });
  await userEvent.click(box);
  expect(await screen.findByText("Agora had a problem.")).toHaveAttribute("role", "alert");
  await waitFor(() => expect(box).toBeChecked());
});

it("is not there when the server does not offer it", async () => {
  vi.spyOn(matching, "overlap").mockResolvedValue({ enabled: false });
  card();
  await act(async () => {});
  expect(screen.queryByRole("switch")).toBeNull();
});
