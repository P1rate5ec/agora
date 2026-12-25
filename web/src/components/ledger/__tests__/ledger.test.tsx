import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LedgerPage from "@/app/(app)/ledger/page";
import AgreementPage from "@/app/(app)/ledger/agreements/[id]/page";
import { setMockMode } from "@/lib/api/http";
import { ledger } from "@/lib/api/ledger";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import * as browser from "@/lib/browserCrypto";

const push = vi.fn();
let id = "ag_paper";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/ledger", useSearchParams: () => new URLSearchParams(), useParams: () => ({ id }) }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); setMockMode(true); resetMock(); });
const card = (text: string) => screen.getByText(text).closest("li")!;

describe("Contribution ledger", () => {
  it("adds work, and lets others confirm or object with a reason", async () => {
    const user = userEvent.setup();
    const { container } = render(<LedgerPage />);
    await screen.findByText("Wrote the solver for the reaction terms.");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Add work" }));
    const sheet = screen.getByRole("dialog", { name: "Add work" });
    await user.click(within(sheet).getByRole("button", { name: "Add to the ledger" }));
    expect(await within(sheet).findByRole("alert")).toHaveTextContent("what was done");
    await user.type(within(sheet).getByLabelText("What did you do?"), "Cleaned the sensor data.");
    await user.click(within(sheet).getByRole("button", { name: "Add to the ledger" }));
    expect(await screen.findByText("Cleaned the sensor data.")).toBeInTheDocument();
    expect(within(card("Cleaned the sensor data.")).queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();

    await user.click(within(card("Wrote the solver for the reaction terms.")).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(card("Wrote the solver for the reaction terms.")).toHaveTextContent(/Confirmed by/));
    await user.click(within(card("Wrote the solver for the reaction terms.")).getByRole("button", { name: "Object" }));
    await user.type(within(card("Wrote the solver for the reaction terms.")).getByRole("textbox"), "We did this together.");
    await user.click(within(card("Wrote the solver for the reaction terms.")).getByRole("button", { name: "Object" }));
    await waitFor(() => expect(card("Wrote the solver for the reaction terms.")).toHaveTextContent("We did this together."));
  });

  it("corrects an entry without losing the old one", async () => {
    const user = userEvent.setup();
    const log = vi.spyOn(ledger, "log");
    render(<LedgerPage />);
    const old = "Fitted the hierarchical model to all 14 stations and checked convergence.";
    await screen.findByText(old);
    await user.click(within(card(old)).getByRole("button", { name: "Correct" }));
    const box = screen.getByLabelText("What did you do?");
    expect(box).toHaveValue(old);
    await user.clear(box);
    await user.type(box, "Fitted the model to 13 stations.");
    await user.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByText("Fitted the model to 13 stations.")).toBeInTheDocument();
    expect(log.mock.calls[0]![0].corrects_id).toBeTruthy();
    expect(card(old)).toHaveTextContent("Replaced by a correction");
  });

  it("shows the credit statement and says what is not settled", async () => {
    const user = userEvent.setup();
    const got = vi.spyOn(browser, "download").mockImplementation(() => {});
    render(<LedgerPage />);
    await user.click(await screen.findByRole("tab", { name: "Credit" }));
    const box = await screen.findByRole("region", { name: "Contributor statement" });
    expect(box).toHaveTextContent(/not confirmed by anyone yet/);
    expect(box).toHaveTextContent(/left out because someone objects/);
    expect(within(box).getByText("Formal analysis")).toBeInTheDocument();
    await user.click(within(box).getByRole("button", { name: /JATS/ }));
    await waitFor(() => expect(got).toHaveBeenCalled());
    expect(await (got.mock.calls[0]![0] as Blob).text()).toContain("<contrib-group");
  });
});

describe("Agreements", () => {
  it("signs exactly the version and text on the screen, after saying it was read", async () => {
    id = "ag_paper";
    const user = userEvent.setup();
    const sign = vi.spyOn(ledger, "sign");
    const { container } = render(<AgreementPage />);
    const box = await screen.findByRole("region", { name: "Your signature" });
    expect(await axeViolations(container)).toEqual([]);
    expect(within(box).getByRole("button", { name: "Sign" })).toBeDisabled();
    await user.click(within(box).getByRole("checkbox"));
    await user.click(within(box).getByRole("button", { name: "Sign" }));
    await waitFor(() => expect(sign).toHaveBeenCalledWith("ag_paper", 2, expect.stringMatching(/^[0-9a-f]{64}$/)));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Your signature" })).not.toBeInTheDocument());
  });

  it("sends it back with a reason instead", async () => {
    id = "ag_paper";
    const user = userEvent.setup();
    render(<AgreementPage />);
    const box = await screen.findByRole("region", { name: "Your signature" });
    await user.click(within(box).getByRole("button", { name: "Ask for changes" }));
    await user.type(within(box).getByRole("textbox"), "Name who keeps the data.");
    await user.click(within(box).getByRole("button", { name: "Send back" }));
    expect(await screen.findByText(/Name who keeps the data/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit the draft" })).toBeInTheDocument();
  });

  it("shows what changed between versions, with words for screen readers", async () => {
    id = "ag_paper";
    render(<AgreementPage />);
    const box = await screen.findByRole("region", { name: "What changed" });
    expect((await within(box).findAllByText("Added:")).length).toBeGreaterThan(0);
    expect(within(box).getAllByText("Removed:").length).toBeGreaterThan(0);
  });

  it("edits a draft against the text it started from, then asks everyone to sign", async () => {
    id = "ag_draft";
    const user = userEvent.setup();
    const edit = vi.spyOn(ledger, "edit");
    const propose = vi.spyOn(ledger, "propose");
    render(<AgreementPage />);
    await user.click(await screen.findByRole("button", { name: "Edit the draft" }));
    await user.clear(screen.getByLabelText("Goals"));
    await user.type(screen.getByLabelText("Goals"), "One shared package by May.");
    await user.type(screen.getByLabelText(/Another part/), "Travel");
    await user.click(screen.getByRole("button", { name: "Add" }));
    await user.type(screen.getByLabelText("Travel"), "Each pays their own.");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText("One shared package by May.")).toBeInTheDocument();
    expect(edit.mock.calls[0]![1]).toMatchObject({ base_sha256: expect.any(String), sections: expect.objectContaining({ x_Travel: "Each pays their own." }) });
    await user.click(screen.getByRole("button", { name: "Ask everyone to sign" }));
    await user.click(screen.getByRole("button", { name: "Ask everyone" }));
    await waitFor(() => expect(propose).toHaveBeenCalledWith("ag_draft"));
    expect(await screen.findByRole("region", { name: "Your signature" })).toBeInTheDocument();
  });
});
