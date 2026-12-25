import { beforeEach, describe, expect, it, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { settleit } from "@/lib/api/settleit";
import { SettleDetail } from "../SettleDetail";
import { SettleList } from "../SettleList";
import { PublicRecord } from "../PublicRecord";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/settle-it" }));

beforeEach(() => { setMockMode(true); resetMock(); push.mockClear(); });
afterEach(() => setMockMode(null));

const click = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));
const type = async (label: string | RegExp, text: string) => userEvent.type(await screen.findByLabelText(label), text);

describe("Settle It", () => {
  it("lists disagreements with whose turn it is, and starts one by picking a person by name", async () => {
    render(<SettleList />);
    expect(await screen.findByText("Do late bloomers lose more seed in warm springs?")).toBeInTheDocument();
    expect(screen.getAllByText("Your turn.").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("combobox"));
    await userEvent.click(await screen.findByRole("option", { name: "Lin Haoran" }));
    await type("What do you disagree about?", "Heat changes the yield");
    await click("Send invitation");
    expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/settle-it\/si_new/));
  });

  it("walks from invitation to a sealed test without ids or JSON", async () => {
    render(<SettleDetail id="si_invite" />);
    await click("Accept");
    await type("What I claim", "Warm springs cost seed");
    await type("What I predict the test will show", "15% less seed");
    await type("What would change my mind", "No difference");
    await click("Submit my claim");
    await type("How the test runs", "Count seed set in warmed and control plots");
    await type("The result that would support Lin Haoran", "Under 5% difference");
    await type("The result that would support you", "Over 10% less seed");
    await type("What counts as inconclusive", "Between 5 and 10%");
    await click("Propose this test");
    await click("Sign version 1");
    await click("Sign");
    expect(await screen.findByText("The sealed test")).toBeInTheDocument();
    await click("Someone independent");
    await userEvent.click(await screen.findByRole("radio", { name: /Kwame Mensah/ }));
    expect(screen.getByText(/Paid tests are not available yet/)).toBeInTheDocument();
    await click("Propose Kwame Mensah");
    await click("Propose");
    expect(await screen.findByText(/The test is being run/)).toBeInTheDocument();
  });

  it("signs exactly what was on the screen: a claim changed meanwhile is refused", async () => {
    await settleit.respondInvite("si_invite", true);
    const mine = { claim: "a", prediction: "b", would_change_mind: "c" };
    await settleit.claim("si_invite", mine);
    await settleit.propose("si_invite", { protocol: "count the seeds", success_criteria: { supports_a: "x", supports_b: "y" }, inconclusive_criteria: "neither" });
    render(<SettleDetail id="si_invite" />);
    await screen.findByRole("button", { name: "Sign version 1" });
    await settleit.claim("si_invite", { ...mine, claim: "other words" });
    await click("Sign version 1");
    await click("Sign");
    expect(await screen.findByRole("alert")).toHaveTextContent("A claim changed after you opened this");
  });

  it("records a result only after a confirmation, as the runner", async () => {
    render(<SettleDetail id="si_run" />);
    await userEvent.click(await screen.findByRole("radio", { name: /Batch A is higher/ }));
    expect(screen.getByRole("button", { name: "Record result" })).toBeDisabled();
    await type("What you saw", "A was 14% higher");
    await click("Record result");
    expect(screen.getByText(/cannot be edited/)).toBeInTheDocument();
    await click("Record it");
    expect(await screen.findByText(/Waiting for both sides to answer/)).toBeInTheDocument();
  });

  it("lets a party contest a result with a reason and add one response", async () => {
    render(<SettleDetail id="si_done" />);
    const link = await screen.findByRole("link", { name: "Open the linked data" });
    expect(link).toHaveAttribute("rel", "noopener noreferrer nofollow");
    await click("Contest it");
    await type("Why do you contest it?", "The blank was skipped");
    await click("Record my objection");
    expect(await screen.findByText("This result is contested.")).toBeInTheDocument();
    await type("Add one short response (optional)", "Run it again");
    await click("Post response");
    expect(await screen.findByText(/Run it again/, { selector: "blockquote" })).toBeInTheDocument();
  });

  it("shows the server's refusal and a missing record plainly", async () => {
    vi.spyOn(settleit, "published").mockRejectedValueOnce(new Error("not found"));
    render(<PublicRecord id="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("not found");
  });
});
