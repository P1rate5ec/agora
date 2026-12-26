// The three "between two sides" screens, against the mock API: every step a person takes, by what they can see.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { referee, type RefereeSession } from "@/lib/api/referee";
import { score, type ScoreProposal } from "@/lib/api/score";
import { statusText } from "@/components/score/words";
import { traveling, type Package } from "@/lib/api/traveling";

const nav = vi.hoisted(() => ({ push: vi.fn(), id: "", query: "" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: nav.push, replace: nav.push, back: vi.fn(), prefetch: vi.fn() }), useParams: () => ({ id: nav.id }),
  usePathname: () => "/x", useSearchParams: () => new URLSearchParams(nav.query),
}));
vi.mock("@/lib/auth/session", async (orig) => ({ ...(await orig<object>()), getSession: () => ({ userId: "u_ada" }) }));

import RefereePage from "@/app/(app)/forgetful-referee/page";
import RefereeCheckPage from "@/app/(app)/forgetful-referee/[id]/page";
import ScorePage from "@/app/(app)/score/page";
import ScoreDetailPage from "@/app/(app)/score/[id]/page";
import TravelingPage from "@/app/(app)/traveling-analysis/page";
import TravelingDetailPage from "@/app/(app)/traveling-analysis/[id]/page";

beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); nav.push.mockReset(); nav.query = ""; });
const click = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const type = async (label: string | RegExp, value: string) => fireEvent.change(await screen.findByLabelText(label), { target: { value } });
const choose = async (label: string | RegExp, option: string | RegExp) => { fireEvent.click(await screen.findByLabelText(label)); fireEvent.click(await screen.findByRole("option", { name: option })); };
const files = async (label: string | RegExp, list: File[]) => fireEvent.change(await screen.findByLabelText(label), { target: { files: list } });

describe("Forgetful Referee", () => {
  it("lists checks with whose turn it is", async () => {
    render(<RefereePage />);
    expect(await screen.findAllByText("With Lin Haoran")).toHaveLength(3);
    expect(screen.getAllByText("Your turn")).toHaveLength(2);
    expect(screen.getByRole("note")).toHaveTextContent(/test server/i);
  });

  it("starts a check with a connection, after the server's question check", async () => {
    const propose = vi.spyOn(referee, "propose");
    nav.id = "x";
    render(<RefereePage />);
    fireEvent.click(await screen.findByRole("tab", { name: "New check" }));
    await choose("The other side", "Lin Haoran");
    await type("Question 1", "What is the method?");
    await click("Propose this check");
    expect(await screen.findByText(/answered with yes or no/)).toBeInTheDocument();
    expect(propose).not.toHaveBeenCalled();
    await type("Question 1", "Do both texts use the same method?");
    await click("Propose this check");
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/forgetful-referee/ref_new1"));
    expect(propose).toHaveBeenCalledWith({ kind: "user", id: "u_ada" }, { kind: "user", id: "u_lin" }, ["Do both texts use the same method?"], "");
  });

  it("goes from agreeing to answers, and asks before sending the text", async () => {
    nav.id = "ref_ask";
    const { unmount } = render(<RefereeCheckPage />);
    await click("Agree to these questions");
    expect(await screen.findByText("Your turn: add your private text")).toBeInTheDocument();
    unmount();
    nav.id = "ref_texts";
    const submit = vi.spyOn(referee, "submit");
    render(<RefereeCheckPage />);
    await type(/Private text/, "our secret plan");
    await click("Send my text");
    expect(submit).not.toHaveBeenCalled();
    await click("Yes, send it");
    expect(await screen.findByText("The referee's answers")).toBeInTheDocument();
    expect(screen.queryByText("our secret plan")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel this check" })).not.toBeInTheDocument();
  });

  it("offers nothing to somebody who cannot act", async () => {
    nav.id = "ref_ask";
    vi.spyOn(referee, "get").mockResolvedValue({ ...(await referee.get("ref_ask")), can_act: false, your_turn: false, can_edit_questions: false, can_cancel: false } as RefereeSession);
    render(<RefereeCheckPage />);
    expect(await screen.findByText(/Only an admin of your group/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Agree|Suggest|Cancel/ })).not.toBeInTheDocument();
  });

  it("says so when the server has no referee, and offers no form", async () => {
    vi.spyOn(referee, "info").mockResolvedValue({ ...(await referee.info()), available: false, text: "Not set up here." });
    render(<RefereePage />);
    expect(await screen.findByText("Not available on this server yet")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "New check" }));
    expect(await screen.findByText(/cannot start here yet/)).toBeInTheDocument();
  });

  it("fills in a private group from its link", async () => {
    nav.query = "with=group:g_private";
    render(<RefereePage />);
    expect(await screen.findByRole("button", { name: "Choose another" })).toBeInTheDocument();
  });
});

describe("Score", () => {
  it("proposes with form rows: no ids, no JSON", async () => {
    const propose = vi.spyOn(score, "propose");
    render(<ScorePage />);
    fireEvent.click(await screen.findByRole("tab", { name: "New score" }));
    await choose("Your group", "Bayesian Methods Reading Group");
    await type("The group with the data", "reef");
    await click("Search");
    await click("Choose Reef Ecology Journal Club");
    await type("Title", "Bleaching test");
    await type(/What is measured/, "Reefs predicted right");
    await type("Name", "Mean Accuracy");
    await click("Propose this score");
    await waitFor(() => expect(nav.push).toHaveBeenCalled());
    expect(propose).toHaveBeenCalledWith({ model_group_id: "g_bayes", data_group_id: "g_reef", title: "Bleaching test", metrics: ["Reefs predicted right"],
      sheet_schema: { fields: [{ name: "mean_accuracy", min: 0, max: 1, decimals: 2 }] }, visibility: "parties", price_minor: 0, currency: "EUR" });
  });

  it("works out the fingerprints, uploads every file and then runs", async () => {
    nav.id = "sc_files";
    const list = vi.spyOn(score, "listFiles");
    render(<ScoreDetailPage />);
    await files("Your data files", [new File(["abc"], "test.csv")]);
    await click("Upload these files");
    await click("Run the score");
    expect(list).toHaveBeenCalledWith("sc_files", "g_bayes", [{ name: "test.csv", sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" }]);
    await click("Yes, run it");
    expect(await screen.findByText("Your turn: sign to open the numbers")).toBeInTheDocument();
  });

  it("refuses a file with a name or size the server refuses", async () => {
    nav.id = "sc_files";
    const list = vi.spyOn(score, "listFiles");
    render(<ScoreDetailPage />);
    await files("Your data files", [new File(["abc"], "my data.csv")]);
    await click("Upload these files");
    expect(await screen.findByRole("alert")).toHaveTextContent(/Rename "my data.csv"/);
    expect(list).not.toHaveBeenCalled();
  });

  it("signs the sheet without seeing the numbers, which open once both signed", async () => {
    nav.id = "sc_sign";
    const sign = vi.spyOn(score, "sign");
    render(<ScoreDetailPage />);
    expect(await screen.findByText(/Nobody has seen them yet/)).toBeInTheDocument();
    expect(screen.queryByText("0.914")).not.toBeInTheDocument();
    await click("Sign for our group");
    await click("Yes, sign");
    expect(await screen.findByText("Signed score sheet")).toBeInTheDocument();
    expect(screen.getByText("0.914")).toBeInTheDocument();
    expect(sign).toHaveBeenCalledWith("sc_sign", "7f3a".repeat(16));
  });

  it("says so when the room is closed but its files are not confirmed erased yet", async () => {
    nav.id = "sc_files";
    const p = await score.get("sc_files");
    vi.spyOn(score, "get").mockResolvedValue({ ...p, erasing: true, waiting_for: [], your_turn: false });
    render(<ScoreDetailPage />);
    expect(await screen.findByText("The room is closed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stop this score" })).toBeNull();
  });

  it("stops an open score by erasing the room, and does not call it signed", async () => {
    nav.id = "sc_files";
    const wipe = vi.spyOn(score, "wipe");
    render(<ScoreDetailPage />);
    await click("Stop this score");
    await click("Yes, end it");
    expect(await screen.findByText("This score is over")).toBeInTheDocument();
    expect(wipe).toHaveBeenCalledWith("sc_files");
    expect(statusText(await score.get("sc_files"))).toBe("Stopped, files erased");
  });

  it("shows a public sheet to somebody from neither group", async () => {
    nav.id = "sc_done";
    const { ApiError } = await import("@/lib/api/http");
    vi.spyOn(score, "get").mockRejectedValue(new ApiError(404, "score proposal not found"));
    render(<ScoreDetailPage />);
    expect(await screen.findByText(/both signed the result/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Erase|Sign/ })).not.toBeInTheDocument();
  });

  it("explains a run that gave no usable numbers", async () => {
    nav.id = "sc_files";
    const p = await score.get("sc_files");
    vi.spyOn(score, "get").mockResolvedValue({ ...p, attempts: 1 } as ScoreProposal);
    render(<ScoreDetailPage />);
    expect(await screen.findByText(/The last run gave no usable numbers/)).toBeInTheDocument();
  });
});

describe("Traveling Analysis", () => {
  it("sends code from plain files: packed, fingerprinted and uploaded", async () => {
    const submit = vi.spyOn(traveling, "submit");
    const upload = vi.spyOn(traveling, "uploadArchive");
    render(<TravelingPage />);
    fireEvent.click(await screen.findByRole("tab", { name: "Send code" }));
    await choose("Data to work on", /Reef transects/);
    await type("Title", "Mean per site");
    await files("Your code files", [new File(["print(1)"], "run.py")]);
    fireEvent.change(screen.getAllByLabelText("Column name")[0]!, { target: { value: "Site" } });
    await type(/Allowed labels/, "north, south");
    await click("Send this analysis");
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/traveling-analysis/ta_new1"));
    const body = submit.mock.calls[0]![0];
    expect(body.code_sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(body.manifest).toEqual({ language: "python", entrypoint: "run.py", allow_free_text: false, output_schema: { max_rows: 50, columns: [{ name: "site", type: "category", values: ["north", "south"] }, { name: "people", type: "count" }] } });
    expect(upload).toHaveBeenCalledTimes(1);
  });

  it("asks for a count column when there are numbers", async () => {
    render(<TravelingPage />);
    fireEvent.click(await screen.findByRole("tab", { name: "Send code" }));
    await choose("Data to work on", /Reef transects/);
    await type("Title", "T");
    await files("Your code files", [new File(["print(1)"], "run.py")]);
    fireEvent.change(screen.getAllByLabelText("Column name")[0]!, { target: { value: "Site" } });
    fireEvent.click(screen.getAllByLabelText("What it holds")[1]!);
    fireEvent.click(await screen.findByRole("option", { name: "Number with decimals" }));
    await click("Send this analysis");
    expect(await screen.findByRole("alert")).toHaveTextContent(/counts how many records/);
  });

  it("approves only the code that was read, runs it and releases the table", async () => {
    nav.id = "ta_review";
    const approve = vi.spyOn(traveling, "approve");
    render(<TravelingDetailPage />);
    expect(await screen.findByText(/group by region/)).toBeInTheDocument();
    const yes = screen.getByRole("button", { name: "Approve this code" });
    expect(yes).toBeDisabled();
    fireEvent.click(screen.getByLabelText("I read all of the code below"));
    fireEvent.click(yes);
    await click("Run it now");
    expect(approve).toHaveBeenCalledWith("ta_review", "a94f".repeat(16), 5, "");
    const table = await screen.findByRole("region", { name: "Results table" });
    expect(within(table).getAllByText("hidden")).toHaveLength(2);
    await click("Release this table");
    await click("Yes, release");
    expect(await screen.findByRole("button", { name: /Save as a table file/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close this request" })).not.toBeInTheDocument();
  });

  it("tells the sender nothing about a run", async () => {
    nav.id = "ta_mine";
    const p = await traveling.get("ta_mine");
    vi.spyOn(traveling, "get").mockResolvedValue({ ...p, status: "approved", next_step: "run", waiting_for: "owner", results: [] } as Package);
    render(<TravelingDetailPage />);
    expect(await screen.findByText(/approved your code/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Run|Release/ })).not.toBeInTheDocument();
  });

  it("does not ask for the code when a plain member of the data's group looks", async () => {
    nav.id = "ta_review";
    const p = await traveling.get("ta_review");
    vi.spyOn(traveling, "get").mockResolvedValue({ ...p, can_act: false, your_turn: false });
    const code = vi.spyOn(traveling, "code");
    render(<TravelingDetailPage />);
    expect(await screen.findByText("Your admins are reading the code")).toBeInTheDocument();
    expect(code).not.toHaveBeenCalled();
  });

  it("warns about hidden characters in code", async () => {
    nav.id = "ta_review";
    vi.spyOn(traveling, "code").mockResolvedValue({ path: "a.py", text: "x", truncated: false, hidden_characters: true, size: 1 });
    render(<TravelingDetailPage />);
    expect(await screen.findByText(/hidden characters/)).toBeInTheDocument();
  });

  it("offers a group's data and adds a file to it", async () => {
    render(<TravelingPage />);
    fireEvent.click(await screen.findByRole("tab", { name: "Our data" }));
    await click("Offer data");
    await type("Title", "New data");
    await click("Save");
    expect(await screen.findByText("No files yet")).toBeInTheDocument();
    const inputs = screen.getAllByLabelText(/Add files/);
    fireEvent.change(inputs[0]!, { target: { files: [new File(["a,b"], "rows.csv")] } });
    expect(await screen.findByText(/rows.csv/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("No files yet")).not.toBeInTheDocument());
  });
});
