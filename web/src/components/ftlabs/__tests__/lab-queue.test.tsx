import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { staffQueues } from "@/lib/api/staffQueues";
import { LabQueue } from "../../staff/queues/LabQueue";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/feature-queues", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); window.localStorage.setItem("agora.mockAdmin", "1"); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

it("finds an expert by name, adds them, and removes them again; no id on screen", async () => {
  const add = vi.spyOn(staffQueues, "addLabStaff"), remove = vi.spyOn(staffQueues, "removeLabStaff");
  render(<LabQueue />);
  fireEvent.click(await screen.findByRole("button", { name: "Add expert to Biology lab" }));
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(await screen.findByText("Type at least three letters of the name.")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Kwame" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  fireEvent.click(await screen.findByRole("button", { name: "Add Kwame Mensah" }));
  await waitFor(() => expect(add).toHaveBeenCalledWith("lab_1", "u_kwame", "Expert"));
  const experts = within(await screen.findByRole("list", { name: "Experts of Biology lab" }));
  expect(await experts.findByText("Kwame Mensah")).toBeInTheDocument();
  expect(document.body.textContent).not.toContain("u_kwame");
  fireEvent.click(experts.getByRole("button", { name: "Remove Kwame Mensah from Biology lab" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith("lab_1", "u_kwame"));
  await waitFor(() => expect(experts.queryByText("Kwame Mensah")).not.toBeInTheDocument());
});
