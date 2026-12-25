import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { ftlabs, type Engagement } from "@/lib/api/ftlabs";
import { seedEngagements } from "@/lib/api/mock/ftlabsSeed";
import { ENDED, STEPS, historyText, hours, nextStep, stepOf } from "../labels";
import { EngagementView } from "../EngagementView";
import { LabsHome } from "../LabsHome";
import { readSpec, specText } from "../SettingsFields";
import { resultLine } from "../TrainingPanel";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/fine-tuning-labs", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); push.mockReset(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

const card = (name: string) => screen.findByRole("region", { name });
const click = (name: string | RegExp, within_: ReturnType<typeof within> | typeof screen = screen) => fireEvent.click(within_.getByRole("button", { name }));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
async function pick(label: string, option: string) {
  fireEvent.click(await screen.findByRole("combobox", { name: label }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
}

describe("the labs page", () => {
  it("shows labs with their people by name, and says that training is practice", async () => {
    render(<LabsHome />);
    expect(await screen.findByText("Biology lab")).toBeInTheDocument();
    expect(screen.getByText("Sofía Ramírez (training lead)")).toBeInTheDocument();
    expect(await screen.findByText(/Practice mode/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/u_sofia|lab_1/);
  });

  it("sends a request in the group's own words and opens the project", async () => {
    const send = vi.spyOn(ftlabs, "request");
    render(<LabsHome />);
    fireEvent.click(await screen.findByRole("button", { name: "Ask Biology lab" }));
    await screen.findByLabelText("What should the model do?");
    click("Send request");
    expect(await screen.findByText("Choose the group this is for.")).toBeInTheDocument();
    await pick("Group", "Bayesian Methods Reading Group");
    type("What should the model do?", "Sort our field notes by species.");
    type(/How will you know it is good/, "Right in 8 of 10 cases");
    click("Send request");
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/fine-tuning-labs\/fe_new_/)));
    expect(send).toHaveBeenCalledWith("lab_1", { group_id: "g_bayes", goal: "Sort our field notes by species.\n\nA good result: Right in 8 of 10 cases", base_model: "", training_location: "agora_managed" });
  });

  it("separates the group's projects from the lab's work, and lets the member withdraw data", async () => {
    render(<LabsHome />);
    fireEvent.click(await screen.findByRole("tab", { name: /Lab work/ }));
    expect(await screen.findByText("Flag counts in our tables that look like typing errors.")).toBeInTheDocument();
    expect(screen.queryByText(/choosing priors/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "My data" }));
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw permission" }));
    expect(screen.getByText(/models made from it are removed/)).toBeInTheDocument();
    click("Withdraw");
    expect(await screen.findByText("Withdrawn")).toBeInTheDocument();
  });
});

describe("a project, seen by the group", () => {
  it("shows the plan in words and agrees to exactly the version on screen", async () => {
    const agree = vi.spyOn(ftlabs, "agree");
    render(<EngagementView id="fe_1" />);
    const plan = within(await card("Plan"));
    expect(plan.getByText(/It must score 80% or more on your exam \(24 questions, version 2\)/)).toBeInTheDocument();
    expect(plan.getByText(/Light \(LoRA\), about 19 minutes/)).toBeInTheDocument();
    expect(plan.getByText("Free")).toBeInTheDocument();
    click("Agree to this plan", plan);
    click("Agree", plan);
    await waitFor(() => expect(screen.getByText("Register the data the model should learn from.")).toBeInTheDocument());
    expect(agree).toHaveBeenCalledWith("fe_1", "01".repeat(32));
    expect(screen.queryByRole("button", { name: "Agree to this plan" })).not.toBeInTheDocument();
  });

  it("registers data with its licence, permission and a fingerprint made in the browser; the file is not sent", async () => {
    const add = vi.spyOn(ftlabs, "addSource"), send = vi.spyOn(ftlabs, "sendFile");
    render(<EngagementView id="fe_1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Register data" }));
    type("Name", "Weekly notes");
    click("Register");
    expect(await screen.findByText("Say whether the data is about people.")).toBeInTheDocument();
    await pick("Is any of it about people?", "No");
    await pick("Licence", "Something else");
    type(/Who gave permission/, "We wrote them.");
    click("Register");
    expect(await screen.findByText("Say in a sentence what the licence allows.")).toBeInTheDocument();
    type("What does the licence allow?", "Use inside our group.");
    fireEvent.change(screen.getByLabelText("The file (optional)"), { target: { files: [new File(["abc"], "secret-name.txt")] } });
    click("Register");
    expect(await screen.findByText("Weekly notes")).toBeInTheDocument();
    expect(add).toHaveBeenCalledWith("fe_1", { descriptor: { name: "Weekly notes", contains_personal_data: "no", size: "3 B", format: "Plain text" }, licence: "other",
      licence_note: "Use inside our group.", consent_basis: "We wrote them.", sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" });
    expect(send).not.toHaveBeenCalled();
  });

  it("accepts only after a counting exam run, then records the hand-over", async () => {
    render(<EngagementView id="fe_2" />);
    let check = within(await card("Check the model"));
    expect(check.getByRole("button", { name: "Accept the model" })).toBeDisabled();
    expect(await check.findByText(/Does not count. It does not carry this model's tag./)).toBeInTheDocument();
    click("Use this result", check);
    expect(await check.findByText(/Someone from the lab has to confirm/)).toBeInTheDocument();
    expect(check.getByRole("button", { name: "Accept the model" })).toBeDisabled(); // one side alone is not enough
    expect(check.queryByRole("button", { name: "Yes, this model was tested" })).toBeNull();
    const [v] = (await ftlabs.get("fe_2")).evals;
    await ftlabs.answerResult("fe_2", v!.id, true); // the lab, on its own screen
    cleanup();
    render(<EngagementView id="fe_2" />);
    check = within(await card("Check the model"));
    await waitFor(() => expect(check.getByRole("button", { name: "Accept the model" })).toBeEnabled());
    click("Accept the model", check);
    click("Accept", check);
    const hand = within(await card("Hand-over"));
    click("We have the model", hand);
    click("Record it", hand);
    expect(await screen.findByText("All done. The model is yours.")).toBeInTheDocument();
    expect(hand.getByText("Bayesian Methods Reading Group")).toBeInTheDocument();
    click("Make the ownership record", hand);
    expect(await hand.findByText("Registered")).toBeInTheDocument();
  });

  it("lets the other side confirm or refuse a linked result, with a reason", async () => {
    const e = seedEngagements()[1]!;
    const waiting = { id: "ev_1", side: "group" as const, status: "waiting" as const, answered_by: "", answer_note: "", can_answer: true, run_id: "xr_2", job_id: "jb_a",
      score: 0.86, passed: true, at: e.created_at, by: "Lin Haoran", current: true };
    vi.spyOn(ftlabs, "get").mockResolvedValue({ ...e, evals: [waiting] });
    const answer = vi.spyOn(ftlabs, "answerResult").mockResolvedValue({ status: "refused" });
    render(<EngagementView id="fe_2" />);
    const check = within(await card("Check the model"));
    expect(await check.findByText(/Added by Lin Haoran for the group/)).toBeInTheDocument();
    click("No", check);
    fireEvent.change(check.getByRole("textbox", { name: "Why does it not belong to this model?" }), { target: { value: "That was the starting model." } });
    click("Refuse", check);
    await waitFor(() => expect(answer).toHaveBeenCalledWith("fe_2", "ev_1", false, "That was the starting model."));
  });

  it("asks for a sentence when the group checks the model itself", async () => {
    const e = seedEngagements()[1]!;
    const mine: Engagement = { ...e, acceptance: { mode: "manual", exam_id: null, threshold: 0 }, ready_to_accept: ["jb_a"] };
    vi.spyOn(ftlabs, "get").mockResolvedValue(mine);
    const accept = vi.spyOn(ftlabs, "accept").mockResolvedValue(mine);
    render(<EngagementView id="fe_2" />);
    const button = await screen.findByRole("button", { name: "Accept the model" });
    expect(button).toBeDisabled();
    type("How did your group check it?", "Three of us tried forty questions.");
    fireEvent.click(button);
    click("Accept");
    await waitFor(() => expect(accept).toHaveBeenCalledWith("fe_2", { job_id: "jb_a", weights_sha256: "7c".repeat(32), note: "Three of us tried forty questions." }));
    expect(screen.queryByText(/House Exam/)).not.toBeInTheDocument();
  });

  it("asks again for permission when the person who gave it has left", async () => {
    const e = seedEngagements()[1]!;
    e.sources[0]!.status = "needs_confirm";
    vi.spyOn(ftlabs, "get").mockResolvedValue(e);
    const confirm = vi.spyOn(ftlabs, "confirmSource").mockResolvedValue(e.sources[0]!);
    render(<EngagementView id="fe_2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm the permission" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Who gave permission to train on it, and how?" }), { target: { value: "The group owns them." } });
    click("Confirm");
    await waitFor(() => expect(confirm).toHaveBeenCalledWith("fe_2", "ds_1", "The group owns them."));
  });

  it("shows no button the person may not use, and says when the project cannot be opened", async () => {
    const e = seedEngagements()[0]!;
    vi.spyOn(ftlabs, "get").mockResolvedValue({ ...e, you_can: { ...e.you_can, is_group_admin: false, agree: false, add_data: false, end: false } });
    const { unmount } = render(<EngagementView id="fe_1" />);
    await card("Plan");
    expect(screen.queryByRole("button", { name: /Agree|Register|End|Take/ })).not.toBeInTheDocument();
    unmount();
    vi.restoreAllMocks();
    render(<EngagementView id="nope" />);
    expect(await screen.findByText(/not found|not enabled/i)).toBeInTheDocument();
  });
});

describe("what happens next", () => {
  it("says that changes were asked for until a new model is there", () => {
    const e = seedEngagements()[1]!;
    const at = e.created_at;
    const h = (...kinds: string[]) => ({ ...e, history: kinds.map((kind) => ({ kind, by: "", note: "", at })) });
    expect(nextStep(h("training_done", "changes_requested"))).toMatch(/You asked for changes/);
    expect(nextStep(h("training_done", "changes_requested", "training_done"))).not.toMatch(/asked for changes/);
  });
});

describe("a project, seen by the lab", () => {
  it("writes a plan with an exam, a pass mark and settings", async () => {
    const propose = vi.spyOn(ftlabs, "propose");
    render(<EngagementView id="fe_4" />);
    fireEvent.click(await screen.findByRole("button", { name: "Write a plan" }));
    click("Send the plan");
    expect(await screen.findByText("Choose the starting model.")).toBeInTheDocument();
    type("Starting model", "Open 7B model");
    type("Milestone 1", "First model");
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Exam" })).toHaveTextContent("Choose an exam"));
    await pick("Exam", "Prior choice questions, version 2, 24 questions");
    type("Pass mark (%)", "75");
    expect(screen.queryByLabelText(/Price/)).not.toBeInTheDocument();
    click("Estimate the time");
    expect(await screen.findByText(/About 1.4 hours of training/)).toBeInTheDocument();
    click("Send the plan");
    expect(await screen.findByText("Waiting for Plankton watchers to agree to the plan.")).toBeInTheDocument();
    expect(propose.mock.calls[0]![1]).toMatchObject({ acceptance_mode: "exam", acceptance_exam_id: "ex_1", acceptance_threshold: 0.75, price_minor: 0, base_model: "Open 7B model",
      milestones: [{ title: "First model", due: null }], plan_spec: { method: "lora", epochs: 3, learning_rate: 0.0002 } });
  });

  it("follows a run through the small progress route and loads the project again when it ends", async () => {
    const progress = vi.spyOn(ftlabs, "progress"), get = vi.spyOn(ftlabs, "get");
    render(<EngagementView id="fe_3" pollMs={20} />);
    expect(await screen.findByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    await waitFor(() => expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "80"));
    expect(get).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/This was a practice run/)).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(2);
    const seen = progress.mock.calls.length;
    await act(() => new Promise((r) => setTimeout(r, 80)));
    expect(progress.mock.calls.length).toBe(seen);  // nothing is running, so it stops asking
  });

  it("stops a run after asking, and shows why a run failed", async () => {
    const e = seedEngagements()[2]!;
    e.jobs.push({ ...e.jobs[0]!, id: "jb_c", status: "failed", failure: "The training computer ran out of memory." });
    vi.spyOn(ftlabs, "get").mockResolvedValue(e);
    const stop = vi.spyOn(ftlabs, "stop").mockResolvedValue(e.jobs[0]!);
    render(<EngagementView id="fe_3" />);
    expect(await screen.findByText("The training computer ran out of memory.")).toBeInTheDocument();
    click("Stop training");
    click("Stop");
    await waitFor(() => expect(stop).toHaveBeenCalledWith("fe_3", "jb_b"));
    expect(screen.queryByRole("button", { name: /Download/ })).not.toBeInTheDocument();  // the lab cannot take the group's model
  });
});

describe("words", () => {
  it("knows the step of every state and never shows a code", () => {
    const e = seedEngagements()[1]!;
    for (const status of ["requested", "scoped", "agreed", "training", "trained", "accepted", "handed_over", "declined", "cancelled", "failed"] as const) {
      const x = { ...e, status };
      expect(stepOf(x)).toBeGreaterThan(0);
      expect(stepOf(x)).toBeLessThanOrEqual(STEPS.length);
      expect(nextStep(x)).not.toMatch(/_|undefined/);
    }
    expect(ENDED).toHaveLength(3);
    expect(historyText("something_new")).toBe("Updated the project");
    expect([hours(0.001), hours(0.5), hours(5.25), hours(100)]).toEqual(["under a minute", "about 30 minutes", "about 5.3 hours", "about 4 days"]);
  });

  it("checks training settings before sending and leaves out what a full training does not use", () => {
    expect(readSpec({ ...specText(), epochs: "1.5" })).toBe("Passes over the data: enter a whole number above 0.");
    expect(readSpec({ ...specText(), learning_rate: "" })).toMatch(/Learning rate/);
    const full = readSpec({ ...specText(), method: "full" });
    expect(full).not.toHaveProperty("lora_rank");
  });

  it("says plainly when a run did not help", () => {
    const j = seedEngagements()[1]!.jobs[0]!;
    expect(resultLine(j)).toMatch(/fell by 41%/);
    expect(resultLine({ ...j, result: { metrics: { eval_loss_before: 1, eval_loss_after: 1.2 } } })).toMatch(/did not get lower/);
    expect(resultLine({ ...j, result: {} })).toBe("");
  });
});
