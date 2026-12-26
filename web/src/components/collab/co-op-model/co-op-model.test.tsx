import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { CoopModel } from "./CoopModel";
import { readDraft, draftOf } from "./RulesForm";
import { coops } from "./client";
import { DEFAULT_RULES, hundredths, money, parsePercent, percent } from "./words";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/co-op-model", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); setMockMode(true); resetMock(); });

const user = () => userEvent.setup();
async function openCoop(tab?: string) {
  const out = render(<CoopModel coopId="co_tide" onOpen={vi.fn()} />);
  await screen.findByRole("tab", { name: "Overview" });
  if (tab) await userEvent.click(screen.getByRole("tab", { name: new RegExp(`^${tab}`) }));
  return out;
}
const HEX = "e".repeat(64);
async function giveFingerprint(form: HTMLElement, hex = HEX) {
  await userEvent.click(within(form).getByText("The file is very big or on another computer"));
  await userEvent.type(within(form).getByLabelText("SHA-256 fingerprint"), hex);
}

describe("numbers", () => {
  it("never go through floating point", () => {
    expect([percent(3333), percent(10_000), percent(1250), percent(5)]).toEqual(["33.33%", "100%", "12.5%", "0.05%"]);
    expect([hundredths("1200.5"), hundredths("0,29"), hundredths("1e3"), hundredths("-1"), hundredths("1.234")]).toEqual([120050, 29, null, null, null]);
    expect([parsePercent("100"), parsePercent("100.01"), parsePercent("")]).toEqual([10_000, null, null]);
    expect(money(120050, "CAD")).toMatch(/200\.50\sCAD$/);
  });
  it("refuses rules the server would refuse, and keeps the ones it sends whole", () => {
    const d = draftOf(DEFAULT_RULES);
    expect(readDraft(d)).toEqual(DEFAULT_RULES);
    expect(readDraft({ ...d, days: "366" })).toMatch(/0 to 365/);
    expect(readDraft({ ...d, reserve: "120" })).toMatch(/0 to 100/);
    expect(readDraft({ ...d, rules: { ...DEFAULT_RULES, licence_text: " " } })).toMatch(/your own licence/);
  });
});

describe("links from alerts", () => {
  it("opens at the part an alert points at, and at the overview for an unknown one", async () => {
    const { unmount } = render(<CoopModel coopId="co_tide" tab="votes" onOpen={vi.fn()} />);
    expect(await screen.findByRole("tab", { name: /^Votes/ })).toHaveAttribute("aria-selected", "true");
    unmount();
    render(<CoopModel coopId="co_tide" tab="nonsense" onOpen={vi.fn()} />);
    expect(await screen.findByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("start page", () => {
  it("starts a co-op from questions, without ids or code", async () => {
    const found = vi.spyOn(coops, "found");
    const onOpen = vi.fn();
    const u = user();
    render(<CoopModel coopId={null} onOpen={onOpen} />);
    await screen.findByRole("link", { name: "Tide gauge model" });
    await u.click(screen.getByRole("button", { name: "Start a co-op" }));
    const form = await screen.findByRole("form", { name: "Start a co-op" });
    await vi.waitFor(() => expect(within(form).getByLabelText("Your group")).toHaveAttribute("data-value", "g_bayes"));
    await u.click(within(form).getByRole("button", { name: "Start the co-op" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Give the co-op a name.");
    await u.type(within(form).getByLabelText("Name"), "River model");
    await u.clear(within(form).getByLabelText("Days of notice before a group is out"));
    await u.type(within(form).getByLabelText("Days of notice before a group is out"), "14");
    await chooseOption(within(form).getByLabelText("How votes count"), "contribution", u);
    await u.click(within(form).getByRole("button", { name: "Start the co-op" }));
    await vi.waitFor(() => expect(onOpen).toHaveBeenCalled());
    expect(found.mock.calls[0]![0]).toMatchObject({ group_id: "g_bayes", name: "River model",
      rulebook: { voting_weights: "contribution", exit: { notice_days: 14 }, revenue_split_bps: { reserve: 1000 } } });
  });

  it("lets an invited admin read the rules, agree and apply", async () => {
    const apply = vi.spyOn(coops, "apply");
    const u = user();
    render(<CoopModel coopId={null} onOpen={vi.fn()} />);
    const send = await screen.findByRole("button", { name: "Apply with this group" });
    await u.click(send);
    expect(screen.getByRole("alert")).toHaveTextContent("Read the rules");
    expect(apply).not.toHaveBeenCalled();
    await u.click(screen.getByLabelText("We read the rules and agree to them"));
    await u.click(send);
    expect(await screen.findByText(/waiting for the co-op’s vote/)).toBeInTheDocument();
    expect(apply).toHaveBeenCalledWith("co_cells", "g_bayes", 1);
  });

  it("says when the feature is switched off", async () => {
    vi.spyOn(coops, "mine").mockRejectedValue(new ApiError(404, "feature not enabled"));
    render(<CoopModel coopId={null} onOpen={vi.fn()} />);
    expect(await screen.findByText("Co-op Model is not switched on here yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start a co-op" })).toBeNull();
  });
});

describe("a co-op", () => {
  it("says so when it is not open to me", async () => {
    render(<CoopModel coopId="nope" onOpen={vi.fn()} />);
    expect(await screen.findByText("This co-op is not open to you")).toBeInTheDocument();
  });

  it("shows what waits for me and brings me there; a vote can be cast", async () => {
    const vote = vi.spyOn(coops, "vote");
    await openCoop();
    await userEvent.click(screen.getByRole("button", { name: "Go to the vote" }));
    const mine = await screen.findByRole("group", { name: /Your vote on License version 1/ });
    expect(screen.getByText(/One year, for its own forecasts only/)).toBeInTheDocument();
    await userEvent.click(within(mine).getByRole("button", { name: "Vote yes" }));
    expect(vote).toHaveBeenCalledWith("cmp_d2", "yes");
    expect(await screen.findByText("No vote is open.")).toBeInTheDocument();
  });

  it("adds data by fingerprint after asking for the rights, and shows a refusal of the server", async () => {
    const add = vi.spyOn(coops, "addData");
    const u = user();
    await openCoop("Data");
    await u.click(await screen.findByRole("button", { name: "Add data" }));
    const form = screen.getByRole("form", { name: "Add data" });
    const send = within(form).getByRole("button", { name: "Add it" });
    await u.type(within(form).getByLabelText("Name of the dataset"), "Buoys");
    await u.type(within(form).getByLabelText("Number of records"), "500");
    await u.click(send);
    expect(within(form).getByRole("alert")).toHaveTextContent("Say why your group may share this data.");
    await u.type(within(form).getByLabelText("Why your group may share it"), "We measured it.");
    await chooseOption(within(form).getByLabelText("Is it about people"), "no", u);
    await giveFingerprint(form, "a".repeat(64));
    await u.click(send);
    expect(await within(form).findByRole("alert")).toHaveTextContent("This exact file is already listed in this co-op.");
    await u.clear(within(form).getByLabelText("SHA-256 fingerprint"));
    await u.type(within(form).getByLabelText("SHA-256 fingerprint"), HEX);
    await u.click(send);
    expect(await screen.findByText("Another group has to check this before it counts.")).toBeInTheDocument();
    expect(add.mock.lastCall![1]).toEqual({ group_id: "g_bayes", name: "Buoys", sha256: HEX, weight: 500, descriptor: { rights: "We measured it.", personal_data: "no" } });
  });

  it("checks another group's data; refusing needs a reason", async () => {
    const check = vi.spyOn(coops, "checkData");
    const u = user();
    await openCoop("Data");
    await u.click(await screen.findByRole("button", { name: "Refuse" }));
    await u.type(screen.getByRole("textbox", { name: "What is wrong with it" }), "Half the rows are empty");
    await u.click(screen.getByRole("button", { name: "Refuse it" }));
    expect(await screen.findByText("Half the rows are empty")).toBeInTheDocument();
    expect(check).toHaveBeenCalledWith("c3", false, "Half the rows are empty");
  });

  it("asks for a round, votes on it and records the result with how it was trained", async () => {
    const propose = vi.spyOn(coops, "propose");
    const u = user();
    await openCoop("Training");
    await u.click(await screen.findByLabelText("Our group’s private server"));
    expect(screen.getByLabelText("A Neutral Ground room")).toBeDisabled();
    await u.click(screen.getByRole("button", { name: "Put it to a vote" }));
    const mine = await screen.findByRole("group", { name: "Your vote on Start a training round" });
    expect(propose).toHaveBeenCalledWith("co_tide", "start_round", { location: { kind: "workspace" } });
    await u.click(within(mine).getByRole("button", { name: "Vote yes" }));
    await vi.waitFor(() => expect(screen.queryByRole("group", { name: "Your vote on Start a training round" })).toBeNull());
    await u.click(screen.getByRole("tab", { name: /^Training/ }));
    await u.click(await screen.findByRole("button", { name: "Record the result" }));
    const form = screen.getByRole("form", { name: "Record the result of round 2" });
    await giveFingerprint(form);
    await u.click(within(form).getByRole("button", { name: "Record it" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Say how and where the model was trained");
    await u.type(within(form).getByLabelText("How and where it was trained"), "On our server, three hours.");
    await u.click(within(form).getByRole("button", { name: "Record it" }));
    expect(await screen.findByText(/Coastal Sensors Lab checks that it holds the same file/)).toBeInTheDocument();
  });

  it("says plainly when there is no place to train, and offers no round", async () => {
    vi.spyOn(coops, "places").mockResolvedValue((["workspace", "neutral_ground", "ftlab"] as const).map((kind) => ({ kind, ready: false, simulated: false,
      reason: kind === "ftlab" ? "No training location is set up: choose one of your own group's agreed lab engagements" : "No training location is set up: your group has no private server" })));
    vi.spyOn(coops, "labJobs").mockResolvedValue([{ id: "e1", group_id: "another", status: "agreed" }]);
    await openCoop("Training");
    expect(await screen.findByText(/No training location is set up, so no round can start/)).toBeInTheDocument();
    expect(screen.getAllByText(/Your group has no private server\./)).toHaveLength(2);
    expect(screen.getByText(/Your group has no running agreement with a lab\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Put it to a vote" })).toBeDisabled();
  });

  it("picks a lab agreement from a list", async () => {
    vi.spyOn(coops, "places").mockResolvedValue([{ kind: "ftlab", ready: false, simulated: false, reason: "No training location is set up: choose one of your own group's agreed lab engagements" }]);
    vi.spyOn(coops, "labJobs").mockResolvedValue([{ id: "e1", group_id: "g_bayes", status: "agreed", goal: "Tide model" }]);
    const propose = vi.spyOn(coops, "propose");
    const u = user();
    await openCoop("Training");
    await u.click(await screen.findByLabelText("A fine-tuning lab"));
    await u.click(screen.getByRole("button", { name: "Put it to a vote" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose the lab agreement.");
    await chooseOption(screen.getByLabelText("Lab agreement"), "e1", u);
    await u.click(screen.getByRole("button", { name: "Put it to a vote" }));
    await vi.waitFor(() => expect(propose).toHaveBeenCalledWith("co_tide", "start_round", { location: { kind: "ftlab", ref: "e1" } }));
  });

  it("shows shares and a split that add up, and puts the split to a vote in cents", async () => {
    const propose = vi.spyOn(coops, "propose");
    const u = user();
    await openCoop("Models");
    expect(await screen.findByRole("row", { name: "Together 100%" })).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Split income" }));
    await u.type(screen.getByLabelText("Amount"), "100.01");
    await u.click(screen.getByRole("button", { name: "Show the split" }));
    expect(await screen.findByText("10.00 CAD")).toBeInTheDocument();
    expect(screen.getByText("30.00 CAD")).toBeInTheDocument();
    expect(screen.getByText("60.01 CAD")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Put it to a vote" }));
    await vi.waitFor(() => expect(propose).toHaveBeenCalledWith("co_tide", "distribute_revenue", { version_id: "v1", amount_minor: 10001, currency: "CAD", period: "" }));
  });

  it("invites from a list, opens a vote on an applicant, and asks before leaving", async () => {
    const invite = vi.spyOn(coops, "invite"), leave = vi.spyOn(coops, "leave");
    const u = user();
    await openCoop("Groups");
    await screen.findByLabelText("Person");
    await chooseOption(screen.getByLabelText("Person"), "u_lin", u);
    await u.click(screen.getByRole("button", { name: "Invite" }));
    expect(await screen.findByText("Lin Haoran is invited.")).toBeInTheDocument();
    expect(invite).toHaveBeenCalledWith("co_tide", "u_lin");
    await u.click(screen.getByRole("button", { name: "Leave the co-op" }));
    expect(leave).not.toHaveBeenCalled();
    await u.click(screen.getByRole("button", { name: "Leave" }));
    expect(await screen.findByText(/Your group gave notice and leaves on/)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Open a vote on River Ecology Group" }));
    expect(await screen.findByRole("group", { name: "Your vote on Admit a group" })).toBeInTheDocument();
  });

  it("offers no action to a member who does not represent the group", async () => {
    const real = await coops.get("co_tide");
    vi.spyOn(coops, "get").mockResolvedValue({ ...real, todo: [], my_groups: [{ ...real.my_groups[0]!, is_representative: false, is_admin: false }] });
    await openCoop();
    expect(screen.getByText(/do not represent it/)).toBeInTheDocument();
    for (const t of ["Training", "Models", "Groups"]) {
      await userEvent.click(screen.getByRole("tab", { name: new RegExp(`^${t}`) }));
      expect(screen.queryByRole("button", { name: /vote|invite|leave|license|split/i })).toBeNull();
    }
  });
});

describe("accessibility", () => {
  it("start page, form and every tab have no axe violations", async () => {
    const home = render(<CoopModel coopId={null} onOpen={vi.fn()} />);
    await screen.findByRole("button", { name: "Apply with this group" });
    await userEvent.click(await screen.findByRole("button", { name: "Start a co-op" }));
    await screen.findByRole("form", { name: "Start a co-op" });
    expect(await axeViolations(home.container)).toEqual([]);
    home.unmount();
    const { container } = await openCoop();
    for (const t of ["Overview", "Votes", "Data", "Training", "Models", "Groups"]) {
      await userEvent.click(screen.getByRole("tab", { name: new RegExp(`^${t}`) }));
      await vi.waitFor(() => expect(container.querySelector("[aria-busy=true]")).toBeNull());
      expect(await axeViolations(container), t).toEqual([]);
    }
  }, 30_000);
});
