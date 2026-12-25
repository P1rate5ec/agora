import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import axe from "axe-core";
import { ApiError, setMockMode } from "@/lib/api/http";
import { houseExam, parseRunnerFile } from "@/lib/api/houseExam";
import { resetMock } from "@/lib/api/mock/router";
import { clearToasts, Toaster } from "@/components/kit";
import { chooseOption } from "@/test/select";
import { ExamDetail } from "../houseexam/ExamDetail";
import { ExamList } from "../houseexam/ExamList";
import { QuestionForm } from "../houseexam/QuestionForm";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/house-exam", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); push.mockClear(); setMockMode(true); resetMock(); });
afterEach(() => { clearToasts(); vi.useRealTimers(); });

const open = async (tab?: string, run: string | null = null) => {
  const user = userEvent.setup();
  const view = render(<><ExamDetail id="ex_1" focusRun={run} /><Toaster /></>);
  await screen.findByRole("tablist");
  if (tab) await user.click(screen.getByRole("tab", { name: new RegExp(tab) }));
  return { user, ...view };
};
const a11y = async (el: Element) => (await axe.run(el, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } })).violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`);

describe("exams of my groups", () => {
  it("lists them with what is waiting, and creates one without asking for an id", async () => {
    const create = vi.spyOn(houseExam, "create");
    const user = userEvent.setup();
    render(<ExamList />);
    expect(await screen.findByRole("link", { name: "Our prior-choice questions" })).toHaveAttribute("href", "/house-exam/ex_1");
    expect(screen.getByText("Answers wait for marks")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New exam" }));
    const form = await screen.findByRole("form", { name: "New exam" });
    await user.type(within(form).getByLabelText("Name of the exam"), "Methods");
    await user.click(within(form).getByRole("button", { name: "Create exam" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/house-exam\/ex_/)));
    expect(create).toHaveBeenCalledWith("g_bayes", "Methods", "local");
  });
  it("says so when loading fails, and when there is none", async () => {
    vi.spyOn(houseExam, "list").mockRejectedValueOnce(new ApiError(503, "Down for a moment")).mockResolvedValueOnce([]);
    const user = userEvent.setup();
    render(<ExamList />);
    expect(await screen.findByText("Down for a moment")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /try again|retry/i }));
    expect(await screen.findByText("No exam yet")).toBeInTheDocument();
  });
});

describe("questions", () => {
  it("shows drafts first, says whose turn it is, and approves one", async () => {
    const review = vi.spyOn(houseExam, "review");
    const { user } = await open();
    expect(screen.getByRole("region", { name: "What happens next" })).toHaveTextContent("2 draft questions wait for someone in the group");
    const drafts = await screen.findByRole("list", { name: "Drafts to review" });
    expect(within(drafts).getAllByRole("listitem")).toHaveLength(2);
    await user.click(within(drafts).getAllByRole("button", { name: "Approve" })[0]!);
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Drafts to review" })).getAllByRole("listitem")).toHaveLength(1));
    expect(review).toHaveBeenCalledWith("ex_1", expect.any(String), true);
  });
  it("asks before it deletes a draft or takes a question out", async () => {
    const review = vi.spyOn(houseExam, "review"), retire = vi.spyOn(houseExam, "retire");
    const { user } = await open();
    await user.click((await screen.findAllByRole("button", { name: "Delete draft" }))[0]!);
    expect(review).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(review).toHaveBeenCalledWith("ex_1", expect.any(String), false));
    await user.click(screen.getByRole("button", { name: /In the exam/ }));
    await user.click((await screen.findAllByRole("button", { name: "Take out" }))[0]!);
    expect(retire).not.toHaveBeenCalled();
    await user.click(within(screen.getByRole("group", { name: /Take this question out/ })).getByRole("button", { name: "Take out" }));
    await waitFor(() => expect(retire).toHaveBeenCalled());
  });
  it("sends percent as a fraction and refuses an answer that is not a number", async () => {
    const submit = vi.fn().mockResolvedValue({}), done = vi.fn();
    const user = userEvent.setup();
    render(<QuestionForm label="Save" submit={submit} onDone={done} />);
    await user.type(screen.getByLabelText("Question"), "How many?");
    await chooseOption(screen.getByLabelText("Kind of answer"), "numeric", user);
    await user.type(screen.getByLabelText("Right answer"), "about ten");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("plain number");
    await user.clear(screen.getByLabelText("Right answer"));
    await user.type(screen.getByLabelText("Right answer"), "4e5");
    await user.clear(screen.getByLabelText("How far off still counts as right"));
    await user.type(screen.getByLabelText("How far off still counts as right"), "5");
    await chooseOption(screen.getByLabelText("Measured in"), "percent", user);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(submit).toHaveBeenCalledWith({ question: "How many?", reference: "4e5", kind: "numeric", rubric: "", tolerance: 0.05, relative: true });
  });
});

describe("runs", () => {
  it("starts only after the person agrees that this model sees the questions", async () => {
    const run = vi.spyOn(houseExam, "run");
    const { user } = await open("Runs");
    await user.click(screen.getByRole("button", { name: "Run the exam" }));
    const form = await screen.findByRole("form", { name: "Run the exam" });
    expect(within(form).getByRole("button", { name: "Start" })).toBeDisabled();
    await user.click(within(form).getByLabelText(/I agree that/));
    await chooseOption(within(form).getByLabelText("Model"), "endpoint:ep_1", user);
    expect(within(form).getByRole("button", { name: "Start" })).toBeDisabled();  // another model: agree again
    await user.click(within(form).getByLabelText(/I agree that Our department's model/));
    await user.click(within(form).getByRole("button", { name: "Start" }));
    await waitFor(() => expect(run).toHaveBeenCalledWith("ex_1", "endpoint:ep_1", "", ""));
    expect(await screen.findByRole("progressbar")).toHaveAttribute("aria-valuemax", "8");
  });
  it("asks for the built-in AI too when it marks another model's answers", async () => {
    const run = vi.spyOn(houseExam, "run");
    const { user } = await open("Runs");
    await user.click(screen.getByRole("button", { name: "Run the exam" }));
    const form = await screen.findByRole("form", { name: "Run the exam" });
    await chooseOption(within(form).getByLabelText("Model"), "endpoint:ep_1", user);
    await user.click(within(form).getByLabelText(/I agree that/));
    await user.click(within(form).getByLabelText(/mark the written answers/));
    expect(within(form).getByRole("button", { name: "Start" })).toBeDisabled();  // more is shown to more: agree again
    await user.click(within(form).getByLabelText(/I agree that .* built-in AI reads the written ones/));
    await user.click(within(form).getByRole("button", { name: "Start" }));
    await waitFor(() => expect(run).toHaveBeenCalledWith("ex_1", "endpoint:ep_1", "", "builtin:standard"));
  });
  it("offers a way back when the exam is gone or not theirs", async () => {
    vi.spyOn(houseExam, "get").mockRejectedValue(new ApiError(403, "not a member of this group"));
    render(<ExamDetail id="ex_1" focusRun={null} />);
    expect(await screen.findByText("You cannot open this exam")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Your exams" })).toHaveAttribute("href", "/house-exam");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
  it("keeps looking while a run is going and stops when it is finished", async () => {
    await houseExam.run("ex_1", "builtin:standard", "Live one", "builtin:standard");
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const runs = vi.spyOn(houseExam, "runs");
    await open("Runs");
    for (let i = 0; i < 9; i++) await act(async () => { await vi.advanceTimersByTimeAsync(4100); });
    expect(screen.queryByRole("progressbar")).toBeNull();
    const n = runs.mock.calls.length;
    await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
    expect(runs.mock.calls.length).toBe(n);
  });
  it("opens the run a notification points at, and marks its answers until the score appears", async () => {
    const waiting = (await houseExam.runs("ex_1")).find((r) => r.status === "needs_grading")!;
    const { user } = await open(undefined, waiting.id);
    const card = await screen.findByRole("listitem", { name: "Careful mode" });
    for (let i = 0; i < 3; i++) await user.click((await within(card).findAllByRole("button", { name: "Right" }))[0]!);
    expect(await within(card).findByText(/% right \(likely between/)).toBeInTheDocument();
  });
  it("shows the reason when the server refuses", async () => {
    vi.spyOn(houseExam, "run").mockRejectedValue(new ApiError(409, "a run with this model is already going"));
    const { user } = await open("Runs");
    await user.click(screen.getByRole("button", { name: "Run the exam" }));
    await user.click(await screen.findByLabelText(/I agree that/));
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByText(/a run with this model is already going/)).toBeInTheDocument();
  });
});

describe("comparing", () => {
  it("gives a verdict in words with its uncertainty", async () => {
    await open("Compare");
    expect(await screen.findByRole("heading", { name: /Switch to New model, first look/ })).toBeInTheDocument();
    expect(screen.getByText(/the true difference could lie anywhere from/)).toBeInTheDocument();
    expect(screen.getByText(/came? up by luck|come up by luck/)).toHaveTextContent("8 questions answered by both");
    expect(await screen.findByText("Which prior did we settle on for the group-level standard deviation in the 2025 reanalysis?")).toBeInTheDocument();
  });
  it("never recommends a switch on too few questions", async () => {
    const real = houseExam.compare;
    vi.spyOn(houseExam, "compare").mockImplementation(async (...a) => ({ ...(await real(...a)), verdict: "inconclusive", reason: "too_few_items", items_compared: 3 }));
    await open("Compare");
    expect(await screen.findByRole("heading", { name: "Too few questions to say" })).toBeInTheDocument();
    expect(screen.queryByText(/Switch to/)).toBeNull();
  });
});

describe("models", () => {
  it("lets an admin allow and forbid, and never shows a key", async () => {
    const approve = vi.spyOn(houseExam, "approve");
    const { user, container } = await open("Models");
    await user.click(screen.getByRole("switch", { name: "Agora's built-in AI, fast" }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith("ex_1", ["builtin:standard", "builtin:deep", "endpoint:ep_1", "group_server", "builtin:fast"]));
    await user.click(screen.getByRole("button", { name: "Connect a model" }));
    expect(await screen.findByLabelText("Access key (if it needs one)")).toHaveAttribute("type", "password");
    expect(container.textContent).toContain("key stored");
  });
  it("gives a plain member no admin controls", async () => {
    const real = houseExam.get;
    vi.spyOn(houseExam, "get").mockImplementation(async (id) => ({ ...(await real(id)), is_admin: false }));
    await open("Models");
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete exam" })).toBeNull();
    expect(screen.getByText("Group admins decide this.")).toBeInTheDocument();
  });
  it("reads only a real results file", () => {
    expect(() => parseRunnerFile("hello")).toThrow(/not a results file/);
    expect(() => parseRunnerFile('{"items":[]}')).toThrow(/not a results file/);
    expect(parseRunnerFile(JSON.stringify({ bundle_id: "b", digest: "d", results: [{ item_id: "i", score: "1" }] })).results[0]!.score).toBeNull();
  });
});

it.each(["Questions", "Runs", "Compare", "Models"])("%s has no accessibility errors", async (tab) => {
  const { container } = await open(tab);
  await waitFor(() => expect(container.querySelector(".sk, .skeleton, [aria-busy=true]")).toBeNull());
  expect(await a11y(container)).toEqual([]);
});
