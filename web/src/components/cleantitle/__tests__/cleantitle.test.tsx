import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import CleanTitlePage from "@/app/(app)/clean-title/page";
import ReportPage from "@/app/(app)/clean-title/[id]/page";
import { cleantitle } from "@/lib/api/cleantitle";
import { setMockMode } from "@/lib/api/http";
import { setMockFeatures } from "@/lib/api/mock/features";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";

const push = vi.fn();
let id = "rep_old";
let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/clean-title", useSearchParams: () => new URLSearchParams(query), useParams: () => ({ id }) }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); query = ""; setMockMode(true); resetMock(); setMockFeatures({ cleantitle: "labs", escrow: "labs", ipregistry: "labs" }); });

describe("Clean Title", () => {
  it("picks the item by name; nobody types an id", async () => {
    const check = vi.spyOn(cleantitle, "check");
    const user = userEvent.setup();
    const { container } = render(<CleanTitlePage />);
    await user.click(screen.getByRole("tab", { name: "New check" }));
    const pick = await screen.findByLabelText("What do you want to check?");
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the item");
    await chooseOption(pick, "ti_model", user);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(check).toHaveBeenCalledWith(expect.objectContaining({ item_id: "ti_model", purpose: "commercial", derivative: true })));
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/clean-title\//)));
  });

  it("starts with the item when opened from its page", async () => {
    query = "item=ti_model";
    render(<CleanTitlePage />);
    await waitFor(() => expect(screen.getByLabelText("What do you want to check?")).toHaveAttribute("data-value", "ti_model"));
  });

  it("explains every finding and what to do next, worst first", async () => {
    id = (await cleantitle.check({ item_id: "ti_model", purpose: "commercial", derivative: true })).report_id;
    const { container } = render(<ReportPage />);
    const box = await screen.findByRole("region", { name: "Findings" });
    const cards = within(box).getAllByRole("listitem");
    expect(cards[0]).toHaveTextContent("Conflict");
    for (const c of cards) expect(c.textContent!.length).toBeGreaterThan(40);
    expect(within(cards[0]!).getByRole("link", { name: "Open the source" })).toHaveAttribute("href", expect.stringMatching(/^https?:/));
    expect(await axeViolations(container)).toEqual([]);
  });

  it("says when a report is out of date and why, and will not attach it", async () => {
    id = "rep_old";
    render(<ReportPage />);
    expect(await screen.findByText("Out of date")).toBeInTheDocument();
    expect(screen.getByText(/terms changed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Attach to this deal" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
  });

  it("attaches a current report to a deal only after a warning", async () => {
    id = (await cleantitle.check({ item_id: "ti_model", purpose: "research", derivative: true })).report_id;
    const attach = vi.spyOn(cleantitle, "attach");
    const user = userEvent.setup();
    render(<ReportPage />);
    const box = await screen.findByRole("region", { name: "Attach to a deal" });
    await waitFor(() => expect(within(box).getByLabelText("Deal")).toBeEnabled());
    await user.click(within(box).getByLabelText("Deal"));
    await user.click(screen.getAllByRole("option")[0]!);
    expect(box).toHaveTextContent(/other side can then read the whole report/);
    await user.click(within(box).getByRole("button", { name: "Attach to this deal" }));
    expect(attach).not.toHaveBeenCalled();
    await user.click(within(box).getByRole("button", { name: "Attach" }));
    await waitFor(() => expect(attach).toHaveBeenCalled());
    expect(await screen.findByText(/attached to a deal/)).toBeInTheDocument();
  });
});
