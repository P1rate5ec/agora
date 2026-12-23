import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { matching } from "@/lib/api";
import { resetMock } from "@/lib/api/mock/router";
import { clearToasts, Toaster } from "@/components/kit";
import { clearQueryCache } from "@/lib/queryCache";
import { SettingsSectionBody } from "@/components/settings/SettingsSection";

beforeEach(() => { setMockMode(true); resetMock(); clearQueryCache(); });
afterEach(() => { vi.restoreAllMocks(); clearToasts(); });

const settings = () => render(<><Toaster /><SettingsSectionBody id="notifications" /></>);
const NAME = "Tell me when new people fit my work";

it("is not in the settings while the server does not offer it (the default)", async () => {
  settings();
  await screen.findByRole("button", { name: /Connect requests/ });
  await act(async () => {});
  expect(screen.queryByRole("switch", { name: NAME })).toBeNull();
  expect(screen.queryByRole("button", { name: /New people who fit your work/ })).toBeNull();
});

it("is off until the member turns it on, says it never names anyone, and lists its channels", async () => {
  vi.spyOn(matching, "newFit").mockResolvedValue({ enabled: true, wanted: false });
  const set = vi.spyOn(matching, "setNewFit").mockImplementation(async (wanted) => ({ enabled: true, wanted }));
  settings();
  const box = await screen.findByRole("switch", { name: NAME });
  expect(box).not.toBeChecked();
  expect(screen.getByText(/says how many, never who/)).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: /New people who fit your work/ })).toBeInTheDocument();
  await userEvent.click(box);
  await waitFor(() => expect(set).toHaveBeenCalledWith(true));
  expect(await screen.findByText("We will tell you when several new people fit your work.")).toBeInTheDocument();
});

it("goes back when saving fails", async () => {
  vi.spyOn(matching, "newFit").mockResolvedValue({ enabled: true, wanted: true });
  vi.spyOn(matching, "setNewFit").mockRejectedValue(new ApiError(500, "Agora had a problem."));
  settings();
  const box = await screen.findByRole("switch", { name: NAME });
  await waitFor(() => expect(box).toBeChecked());
  await userEvent.click(box);
  expect(await screen.findByText("Agora had a problem.")).toHaveAttribute("role", "alert");
  expect(box).toBeChecked();
});
