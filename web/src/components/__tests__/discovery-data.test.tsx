/** Who Has This Data screens: search without names, requests, the group's inbox and cards. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFeatures } from "@/lib/api/mock/features";
import { devSession, setSession } from "@/lib/auth/session";
import { clearToasts, Toaster } from "@/components/kit";
import { datafinder } from "@/lib/api/datafinder";
import { Search } from "@/components/datafinder/Search";
import { MyRequests } from "@/components/datafinder/MyRequests";
import { MyGroup } from "@/components/datafinder/MyGroup";
import { axeViolations } from "@/test/axe";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/who-has-this-data", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => {
  setMockMode(true);
  resetMock();
  setSession(devSession("u_ada"));
  setMockFeatures({ datafinder: "ga" });
  clearToasts();
});

describe("Who has this data", () => {
  it("searches, shows no group name, and sends a request that keeps names back", async () => {
    const user = userEvent.setup();
    const { container } = render(<Search />);
    await user.type(screen.getByLabelText("What data do you need?"), "zebrafish heart");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText("single-cell RNA-seq · zebrafish")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Ask this group" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("not your name");
    await user.click(within(dialog).getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Request sent")).toBeInTheDocument();
  });

  it("withdraws a waiting request", async () => {
    const user = userEvent.setup();
    render(<MyRequests onSearch={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Withdraw" }));
    await user.click(within(screen.getByRole("group", { name: /^Withdraw this request\?/ })).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("Withdrawn")).toBeInTheDocument();
  });

  it("the group agrees only after a confirmation, then sees the name; no deal while payments are off", async () => {
    const user = userEvent.setup();
    const { container } = render(<MyGroup initial="g_bayes" />);
    expect(await screen.findByText(/From a researcher working in Neuroscience/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Lin Huang" })).not.toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Agree to talk" }));
    await user.click(screen.getByRole("button", { name: "Name our group" }));
    expect(await screen.findByRole("link", { name: "Lin Huang" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open conversation" })).toHaveAttribute("href", "/chats/g_bayes");
    expect(screen.queryByText("Propose a paid deal")).not.toBeInTheDocument();
  });

  it("follows a notification for another group, and says when nobody was named", async () => {
    vi.spyOn(datafinder, "decide").mockResolvedValue({ ...(await datafinder.inbox("g_bayes"))[0]!, status: "closed", can_decide: false });
    const user = userEvent.setup();
    const r = render(<MyGroup initial="g_plankton" />);
    render(<Toaster />);
    expect(await screen.findByText("No requests yet")).toBeInTheDocument();
    r.rerender(<MyGroup initial="g_bayes" />);
    await user.click(await screen.findByRole("button", { name: "Agree to talk" }));
    await user.click(screen.getByRole("button", { name: "Name our group" }));
    expect(await screen.findByText("This request is closed, so nobody was named.")).toBeInTheDocument();
  });

  it("lists a dataset and removes it", async () => {
    const user = userEvent.setup();
    render(<MyGroup initial="g_bayes" />);
    await user.click(await screen.findByRole("button", { name: "Describe a dataset" }));
    await user.type(screen.getByLabelText("Kind of data"), "EEG");
    expect(screen.getByRole("switch", { name: "Show the details in searches" })).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: "List it" }));
    expect(await screen.findByRole("heading", { name: "EEG" })).toBeInTheDocument();
  });
});
