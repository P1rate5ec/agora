import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { matching } from "@/lib/api/matching";
import { resetMock } from "@/lib/api/mock/router";
import { clearToasts, Toaster } from "@/components/kit";
import { RecognitionCard } from "../RecognitionCard";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { vi.restoreAllMocks(); clearToasts(); });

const card = () => render(<><Toaster /><RecognitionCard /></>);
const NAME = "Let my co-authors recognise me";

it("is not there when the server does not offer the setting", async () => {
  vi.spyOn(matching, "recognition").mockResolvedValue({ enabled: false });
  card();
  await act(async () => {});
  expect(screen.queryByRole("heading", { name: "Recognised by co-authors" })).toBeNull();
});

it("turns recognition off at once and says what that does and does not do", async () => {
  vi.spyOn(matching, "recognition").mockResolvedValue({ enabled: true, recognised: true });
  const set = vi.spyOn(matching, "setRecognition").mockResolvedValue({ enabled: true, recognised: false });
  card();
  const box = await screen.findByRole("switch", { name: NAME });
  expect(box).toBeChecked();
  expect(screen.getByText(/erased from matching/)).toBeInTheDocument();
  expect(screen.getByText(/Conflict of interest checks/)).toBeInTheDocument();
  await userEvent.click(box);
  await waitFor(() => expect(set).toHaveBeenCalledWith(false));
  expect(box).not.toBeChecked();
  await screen.findByText("Saved. Suggestions no longer link you to your co-authors.");
});

it("goes back to the earlier choice when saving fails", async () => {
  vi.spyOn(matching, "recognition").mockResolvedValue({ enabled: true, recognised: false });
  vi.spyOn(matching, "setRecognition").mockRejectedValue(new ApiError(500, "Agora had a problem."));
  card();
  const box = await screen.findByRole("switch", { name: NAME });
  await waitFor(() => expect(box).not.toBeChecked());
  await userEvent.click(box);
  expect(await screen.findByText("Agora had a problem.")).toHaveAttribute("role", "alert");
  expect(box).not.toBeChecked();
});

it("offers a retry when the setting cannot be read", async () => {
  const get = vi.spyOn(matching, "recognition").mockRejectedValueOnce(new ApiError(500, "down")).mockResolvedValue({ enabled: true, recognised: true });
  card();
  await screen.findByText("This setting could not be loaded.");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("switch", { name: NAME })).toBeChecked();
  expect(get).toHaveBeenCalledTimes(2);
});
