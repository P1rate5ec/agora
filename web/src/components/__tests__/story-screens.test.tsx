// Blind Spot Report, The Making Of and Folklore File screens against the mock API.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { ApiError } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { folklore } from "@/lib/api/folklore";
import { makingof } from "@/lib/api/makingof";
import { rosetta } from "@/lib/api/rosetta";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import RosettaPage from "@/app/(app)/rosetta/page";
import MakingOfPage from "@/app/(app)/making-of/page";
import FolklorePage from "@/app/(app)/folklore/page";
import { StoryView } from "@/components/makingof/StoryView";
import { chooseOption } from "@/test/select";

const nav = vi.hoisted(() => ({ search: "", push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: nav.push, replace: vi.fn() }), usePathname: () => "/x",
  useSearchParams: () => new URLSearchParams(nav.search), useParams: () => ({}) }));
beforeEach(() => { setMockMode(true); resetMock(); vi.restoreAllMocks(); nav.search = ""; nav.push.mockClear(); });

describe("Blind Spot Report", () => {
  it("sends nothing before consent, then shows the report with one-tap feedback", async () => {
    const user = userEvent.setup();
    const consent = vi.spyOn(rosetta, "consent");
    render(<RosettaPage />);
    expect(await screen.findByRole("heading", { name: "Before your first report" })).toBeInTheDocument();
    expect(screen.getByText(/outside literature search service/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Places to look" })).toBeNull();
    expect(consent).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "I agree, write my report" }));
    const list = await screen.findByRole("list", { name: "Places to look" });
    const feedback = vi.spyOn(rosetta, "feedback");
    await user.click(within(list).getByRole("button", { name: /useful/i }));
    expect(feedback).toHaveBeenCalledWith("k1", "useful");
  });

  it("keeps the report and its delete button after searches are stopped", async () => {
    await rosetta.consent(true);
    await rosetta.report();
    await rosetta.consent(false);
    render(<RosettaPage />);
    expect(await screen.findByRole("heading", { name: "Searches are off" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Places to look" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete this report" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Write a new report" })).toBeNull();
  });
});

describe("The Making Of", () => {
  it("drafts for a chosen group and opens it, without any typed id", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(makingof, "create");
    render(<MakingOfPage />);
    const start = await screen.findByRole("button", { name: "Draft the story" });
    expect(start).toBeDisabled();
    const box = screen.getByRole("combobox", { name: "Group" });
    await vi.waitFor(() => expect(box).toHaveTextContent("Choose a group"));
    await chooseOption(box, "g_bayes", user);
    await user.click(start);
    await vi.waitFor(() => expect(nav.push).toHaveBeenCalled());
    expect(create.mock.calls[0]![0]).toBe("g_bayes");
  });

  it("approves the exact version shown, then only offers what is possible", async () => {
    const user = userEvent.setup();
    const approve = vi.spyOn(makingof, "approve");
    render(<StoryView id="st_1" />);
    expect(await screen.findByRole("heading", { name: "Who has to approve" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publish to the feed" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Approve these words" }));
    expect(approve).toHaveBeenCalledWith("st_1", "v1");
    expect(await screen.findByRole("button", { name: "Publish to the feed" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve these words" })).toBeNull();
  });

  it("will not save a line without evidence", async () => {
    const user = userEvent.setup();
    render(<StoryView id="st_1" />);
    await user.click(await screen.findByRole("button", { name: "Edit the words" }));
    await user.click(screen.getByRole("button", { name: "Add a line" }));
    await user.type(screen.getByRole("textbox", { name: "Line 3" }), "Nothing backs this.");
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });

  it("shows an error for a story that is not there", async () => {
    render(<StoryView id="st_nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("story not found");
  });
});

describe("Folklore File", () => {
  it("browses, searches and reports once", async () => {
    const user = userEvent.setup();
    const report = vi.spyOn(folklore, "report");
    render(<FolklorePage />);
    expect(await screen.findByText(/glow discharge/)).toBeInTheDocument();
    await user.type(screen.getByRole("searchbox", { name: "Search" }), "zebrafish{Enter}");
    expect(await screen.findByText("Nothing matches.")).toBeInTheDocument();
    await user.clear(screen.getByRole("searchbox", { name: "Search" }));
    await user.type(screen.getByRole("searchbox", { name: "Search" }), "glow{Enter}");
    await user.click(await screen.findByRole("button", { name: "Report" }));
    await user.type(screen.getByRole("textbox", { name: "What is wrong with it?" }), "not true");
    await user.click(screen.getAllByRole("button", { name: "Report" }).at(-1)!);
    expect(report).toHaveBeenCalledWith("fk_1", "not true");
    expect(await screen.findByText("You reported this")).toBeInTheDocument();
  });

  it("opens the review inbox from a notification link and records a vote", async () => {
    const user = userEvent.setup();
    nav.search = "tab=review";
    const vote = vi.spyOn(folklore, "vote");
    render(<FolklorePage />);
    await user.click(await screen.findByRole("button", { name: "This is true" }));
    expect(vote).toHaveBeenCalledWith("fr_1", "confirm");
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
  });

  it("submits a statement and says when there are too few insiders", async () => {
    const user = userEvent.setup();
    nav.search = "tab=mine";
    const submit = vi.spyOn(folklore, "submit");
    render(<FolklorePage />);
    expect(await screen.findByText(/not yet enough insiders/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Its name"), "pattern formation");
    await user.type(screen.getByRole("textbox", { name: "The unwritten rule" }), "Always show the noise sweep first.");
    await user.click(screen.getByRole("button", { name: "Send for checking" }));
    expect(submit).toHaveBeenCalledWith("method", "pattern formation", "Always show the noise sweep first.");
  });

  it("says it is not open when the server has the flag off", async () => {
    vi.spyOn(folklore, "reviews").mockRejectedValue(new ApiError(404, "feature not enabled"));
    render(<FolklorePage />);
    expect(await screen.findByText(/not open on this server/)).toBeInTheDocument();
    expect(screen.queryByRole("tablist")).toBeNull();
  });
});

describe("notification links", () => {
  const n = (kind: string, data: Record<string, unknown>): Notification =>
    ({ id: "n1", kind, source: "agora", title: "t", body: "", data, read: false, created_at: "2026-12-20T00:00:00Z" });
  it("goes to the story, the review inbox or my statements", () => {
    expect(notificationLink(n("makingof.approval", { story_id: "st_1", group_id: "g1" }))).toBe("/making-of/st_1");
    expect(notificationLink(n("folklore.review", { review_id: "r" }))).toBe("/folklore?tab=review");
    expect(notificationLink(n("folklore.status", { statement_id: "s" }))).toBe("/folklore?tab=mine");
  });
});

describe("after the live walk", () => {
  it("does not ask for permission to a search that is not set up", async () => {
    const r = await rosetta.report();
    vi.spyOn(rosetta, "report").mockResolvedValue({ ...r, search_available: false });
    render(<RosettaPage />);
    expect(await screen.findByRole("heading", { name: "Not available yet" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /I agree/ })).toBeNull();
  });

  it("a second save of old words does not overwrite someone else's newer ones", async () => {
    const user = userEvent.setup();
    const seen = (await makingof.get("st_1")).version;
    render(<StoryView id="st_1" />);
    await user.click(await screen.findByRole("button", { name: "Edit the words" }));
    await makingof.edit("st_1", [{ text: "Newer words.", refs: ["T1"] }], "Newer title", seen);
    const edit = vi.spyOn(makingof, "edit");
    for (let i = 0; i < 2; i += 1) {
      await user.click(await screen.findByRole("button", { name: "Save changes" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("changed the story");
    }
    expect(edit.mock.calls.map((c) => c[3])).toEqual([seen, seen]);
    expect((await makingof.get("st_1")).title).toBe("Newer title");
  });
});
