// Asking somebody you know to run the test: said openly, agreed by both.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { settleit } from "@/lib/api/settleit";
import { SettleDetail } from "../SettleDetail";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/settle-it" }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });
afterEach(() => setMockMode(null));
const click = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));

it("says that you know them too before you agree", async () => {
  const approve = vi.spyOn(settleit, "approveRunner");
  render(<SettleDetail id="si_ask" />);
  expect(await screen.findByText("Lin Haoran knows this person.")).toBeInTheDocument();
  expect(screen.getByText(/You know this person too. If you agree, Lin Haoran sees that/)).toBeInTheDocument();
  await click("Agree, and say that I know them");
  await waitFor(() => expect(approve).toHaveBeenCalledWith("si_ask", true));
  expect(await screen.findByText("Lin Haoran and you know this person.")).toBeInTheDocument();
});

it("offers your own people by name and proposes them as such", async () => {
  await settleit.rejectRunner("si_ask");
  const propose = vi.spyOn(settleit, "proposeRunner");
  render(<SettleDetail id="si_ask" />);
  await click("Someone I know");
  expect(await screen.findByText(/is told that you know the person/)).toBeInTheDocument();
  await userEvent.click(await screen.findByRole("radio", { name: /Grace Lindqvist/ }));
  await click("Propose Grace Lindqvist");
  await click("Propose");
  await waitFor(() => expect(propose).toHaveBeenCalledWith("si_ask", "u_grace", undefined, true));
});
