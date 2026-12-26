import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Toaster, clearToasts } from "@/components/kit";
import { ApiError, setMockMode } from "@/lib/api/http";
import { setMockFeatures } from "@/lib/api/mock/features";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { tally } from "./client";
import { HasAnyoneTried } from "./HasAnyoneTried";

let params = "";
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(params), usePathname: () => "/has-anyone-tried",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }) }));

function show(query = "") {
  params = query;
  const user = userEvent.setup();
  const out = render(<><HasAnyoneTried /><Toaster /></>);
  return { user, ...out };
}
const card = (text: RegExp) => screen.findByRole("listitem", { name: text });

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures({ tally: "ga", agents: "ga" }); });
afterEach(() => { cleanup(); clearToasts(); vi.restoreAllMocks(); setMockMode(null); });

describe("Has Anyone Tried This?", () => {
  it("asks a question and shows it waiting, without a number", async () => {
    const ask = vi.spyOn(tally, "ask");
    const { user } = show();
    await user.click(screen.getByRole("button", { name: "Send question" }));
    expect(screen.getByText("Write at least 10 characters.")).toHaveAttribute("role", "alert");
    await user.type(screen.getByLabelText("Your question"), "Has anyone tried drying agar plates upside down?");
    await user.type(screen.getByLabelText("Topics (optional)"), "agar{Enter}");
    await chooseOption(screen.getByRole("combobox", { name: "Show the tally after" }), "5", user);
    await user.click(screen.getByRole("button", { name: "Send question" }));
    const mine = await card(/agar plates/);
    expect(ask).toHaveBeenCalledWith({ text: "Has anyone tried drying agar plates upside down?", tags: ["agar"], k: 5, wording_ok: false });
    expect(mine).toHaveTextContent("Waiting for answers");
    expect(mine).toHaveTextContent("at least 5 groups");
    expect(within(mine).queryByText("Groups that answered")).toBeNull();
  });

  it("warns about naming a paper: reword first, or send it anyway", async () => {
    const ask = vi.spyOn(tally, "ask");
    const { user } = show();
    await user.type(screen.getByLabelText("Your question"), "Did the Quillfeather 2024 protocol work?");
    await user.click(screen.getByRole("button", { name: "Send question" }));
    const sheet = await screen.findByRole("dialog", { name: "Check your wording" });
    expect(sheet).toHaveTextContent("seems to name a paper");
    await user.click(within(sheet).getByRole("button", { name: "Change the wording" }));
    expect(ask).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Your question")).toHaveValue("Did the Quillfeather 2024 protocol work?");
    await user.click(screen.getByRole("button", { name: "Send question" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Send as it is" }));
    await card(/Quillfeather/);
    expect(ask.mock.calls[0]![0].wording_ok).toBe(true);
  });

  it("shows a tally, ends, deletes and rewords a question", async () => {
    const { user, container } = show("view=mine");
    const ready = await card(/NUTS/);
    expect(ready).toHaveTextContent("Tally ready");
    expect(ready).toHaveTextContent("5 tried, 3 couldn't reproduce it");
    expect(within(ready).getByText("Memory was the limit, not speed.")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);

    const kelp = await card(/kelp/);
    await user.click(within(kelp).getByRole("button", { name: "End now" }));
    await user.click(within(kelp).getByRole("button", { name: "Yes, end it" }));
    await waitFor(() => expect(kelp).toHaveTextContent("Ending"));
    expect(within(kelp).queryByRole("button", { name: "End now" })).toBeNull();
    await user.click(within(kelp).getByRole("button", { name: "Delete" }));
    await user.click(within(kelp).getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(screen.queryByRole("listitem", { name: /kelp/ })).toBeNull());

    const ask = vi.spyOn(tally, "ask");
    await user.click(within(ready).getByRole("button", { name: "Change and ask again" }));
    expect(screen.getByRole("form", { name: "Change the question" })).toHaveTextContent("deletes the old question");
    await user.type(screen.getByLabelText("Your question"), " On a laptop.");
    await user.click(screen.getByRole("button", { name: "Send the new wording" }));
    await card(/On a laptop/);
    expect(ask.mock.calls[0]![0].replaces).toBe("tq_1");
    expect(screen.getAllByRole("listitem", { name: /NUTS/ })).toHaveLength(1);
  });

  it("answers for the group with an AI draft, and says an answer is final", async () => {
    const respond = vi.spyOn(tally, "respond");
    const { user, container } = show("view=answer&group=g_bayes");
    const item = await card(/variational/);
    await user.click(within(item).getByRole("button", { name: "Look in our notes with AI" }));
    const draft = await within(item).findByRole("region", { name: "AI draft" });
    expect(draft).toHaveTextContent("AI");
    expect(draft).toHaveTextContent("Only your group sees this");
    await user.click(within(item).getByRole("button", { name: "Answer" }));
    await user.click(within(item).getByRole("button", { name: "Send answer" }));
    expect(within(item).getByRole("alert")).toHaveTextContent("Choose whether your group tried it");
    await user.click(within(item).getByRole("radio", { name: "Yes, we tried it" }));
    await user.click(within(item).getByRole("button", { name: "Send answer" }));
    expect(within(item).getByRole("alert")).toHaveTextContent("Choose what happened");
    await user.click(within(item).getByRole("radio", { name: "Mixed results" }));
    await user.type(within(item).getByLabelText("Note (optional)"), "Intervals too narrow.");
    expect(item).toHaveTextContent("cannot be changed or taken back");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(item).getByRole("button", { name: "Send answer" }));
    await waitFor(() => expect(respond).toHaveBeenCalledWith("td_4", { choice: "answer", tried: true, outcome: "mixed", note: "Intervals too narrow.", wording_ok: false }));
    const done = within(await screen.findByRole("list", { name: "Decided" }));
    expect(await done.findByRole("listitem", { name: /variational/ })).toHaveTextContent("Your group answered");
    expect(done.queryByRole("button", { name: "Answer" })).toBeNull();
    await waitFor(() => expect(screen.getByRole("tab", { name: /Answer/ })).toHaveTextContent("1"));
  });

  it("counts, stays silent and changes silence; says why there is no draft", async () => {
    const { user } = show("view=answer");
    const item = await card(/calibration/);
    await user.click(within(item).getByRole("button", { name: "Look in our notes with AI" }));
    await waitFor(() => expect(within(item).getByRole("status")).toHaveTextContent("No draft: none of the notes"));
    await user.click(within(item).getByRole("button", { name: "Stay silent" }));
    const silent = within(await screen.findByRole("list", { name: "Decided" })).getByRole("listitem", { name: /calibration/ });
    expect(silent).toHaveTextContent("Your group stays silent");
    expect(within(silent).getByRole("button", { name: "Answer after all" })).toBeInTheDocument();
    await user.click(within(silent).getByRole("button", { name: "Just count us" }));
    await user.click(within(silent).getByRole("button", { name: "Yes, count us" }));
    await waitFor(() => expect(screen.getByRole("listitem", { name: /calibration/ })).toHaveTextContent("Your group was counted"));
  });

  it("tells the member when a colleague was faster, and lets them report a question", async () => {
    vi.spyOn(tally, "respond").mockRejectedValue(new ApiError(409, "your group already decided on this question"));
    const report = vi.spyOn(tally, "report");
    const { user } = show("view=answer");
    const item = await card(/calibration/);
    await user.click(within(item).getByRole("button", { name: "Stay silent" }));
    expect(await within(item).findByRole("alert")).toHaveTextContent("already decided");
    await user.click(within(item).getByRole("button", { name: "Report" }));
    await user.click(within(item).getByRole("button", { name: "Send report" }));
    await waitFor(() => expect(report).toHaveBeenCalledWith("td_5", "harassment", ""));
  });

  it("says in plain words that a question went away while it was open", async () => {
    vi.spyOn(tally, "respond").mockRejectedValue(new ApiError(404, "inbox item not found"));
    const { user } = show("view=answer");
    const [first] = await screen.findAllByRole("button", { name: "Stay silent" });
    await user.click(first!);
    expect(await screen.findByText(/The asker ended or withdrew this question/)).toHaveAttribute("role", "alert");
  });

  it("keeps notes and settings per group; a plain member only reads settings", async () => {
    const save = vi.spyOn(tally, "saveSettings");
    const { user, container } = show("view=group&group=g_bayes");
    await user.type(await screen.findByLabelText("What you tried and what happened"), "Tried tempering, no gain.");
    await user.click(screen.getByRole("checkbox", { name: /AI may read this note/ }));
    await user.click(screen.getByRole("button", { name: "Save note" }));
    const mine = (await screen.findByText("Tried tempering, no gain.")).closest("li")!;
    expect(mine).toHaveTextContent("Not for AI");
    await user.click(within(mine).getByRole("button", { name: "Change" }));
    const edit = await screen.findByRole("form", { name: "Change note" });
    await user.type(within(edit).getByLabelText("What you tried and what happened"), " At all.");
    await user.click(within(edit).getByRole("button", { name: "Save note" }));
    expect(await screen.findByText("Tried tempering, no gain. At all.")).toBeInTheDocument();
    const theirs = screen.getByRole("listitem", { name: "Note by Lin Haugen" });
    expect(within(theirs).queryByRole("button", { name: "Change" })).toBeNull();
    await user.click(within(theirs).getByRole("button", { name: "Delete" }));
    await user.click(within(theirs).getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(theirs).not.toBeInTheDocument());

    await user.click(await screen.findByRole("switch", { name: "Our group gets questions" }));
    await user.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("g_bayes", { opted_out: true, topics: ["Bayesian inference", "MCMC"], topics_only: false }));
    expect(await axeViolations(container)).toEqual([]);

    await chooseOption(screen.getByRole("combobox", { name: "Group" }), "g_plankton", user);
    expect(await screen.findByText("A group admin can change this.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save settings" })).toBeNull();
  });

  it("shows loading errors with a retry, no groups, and a switched-off feature", async () => {
    const mine = vi.spyOn(tally, "mine").mockRejectedValueOnce(new ApiError(0, "Could not reach Agora."));
    const { user } = show("view=mine");
    expect(await screen.findByText(/Could not reach Agora/)).toBeInTheDocument();
    mine.mockResolvedValue([]);
    await user.click(screen.getByRole("button", { name: /try again|retry/i }));
    expect(await screen.findByText("No questions yet")).toBeInTheDocument();
    cleanup();
    const groups = vi.spyOn(tally, "groups").mockResolvedValue([]);
    show("view=answer");
    expect(await screen.findByText("You are not in a group yet")).toBeInTheDocument();
    cleanup();
    groups.mockRejectedValue(new ApiError(404, "Not Found"));
    show();
    expect(await screen.findByText(/is not enabled yet/)).toBeInTheDocument();
  });

  it("has labelled controls on the ask form", async () => {
    const { container } = show();
    await screen.findByRole("tab", { name: /Answer/ });
    expect(await axeViolations(container)).toEqual([]);
  });
});
