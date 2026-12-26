import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockFeatures } from "@/lib/api/mock/features";
import { resetMock } from "@/lib/api/mock/router";
import { setMockMode } from "@/lib/api/http";
import { paperrooms } from "@/lib/api/paperrooms";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { ClubList } from "../ClubList";
import { ClubPage } from "../ClubPage";
import { toInstant } from "../Meetings";
import { OpenRoom } from "../OpenRoom";
import { ReadingMapPage } from "../ReadingMapPage";
import { MyRooms, NetworkRooms } from "../RoomList";
import { RoomPage } from "../RoomPage";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: push }), usePathname: () => "/paper-rooms", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures({ paperrooms: "ga", agents: "ga" }); push.mockReset(); });

describe("finding a paper and opening a room", () => {
  it("shows what was found and opens a private room by default", async () => {
    const user = userEvent.setup();
    const { container } = render(<OpenRoom />);
    await user.type(screen.getByLabelText(/Link to the paper/), "https://doi.org/10.1234/x");
    await user.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByText(/A paper about 10.1234\/x/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "People I add" })).toBeChecked();
    expect(await axeViolations(container)).toEqual([]);
    const spy = vi.spyOn(paperrooms, "create");
    await user.click(screen.getByRole("button", { name: "Open a room" }));
    expect(spy).toHaveBeenCalledWith({ identifier: "https://doi.org/10.1234/x", audience: "mine", ai_summary: true });
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/paper-rooms\/pr_/)));
  });

  it("offers no AI summary while AI is switched off on Agora", async () => {
    setMockFeatures({ paperrooms: "ga" });
    const user = userEvent.setup();
    render(<OpenRoom />);
    await user.type(screen.getByLabelText(/Link to the paper/), "https://doi.org/10.1234/x");
    await user.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByText(/A paper about 10.1234\/x/)).toBeInTheDocument();
    expect(screen.queryByText("AI summary")).toBeNull();
    const spy = vi.spyOn(paperrooms, "create");
    await user.click(screen.getByRole("button", { name: "Open a room" }));
    expect(spy).toHaveBeenCalledWith({ identifier: "https://doi.org/10.1234/x", audience: "mine", ai_summary: false });
  });

  it("offers to type a paper nobody can find, and says plainly what it could not read", async () => {
    const user = userEvent.setup();
    render(<OpenRoom />);
    const box = screen.getByLabelText(/Link to the paper/);
    await user.type(box, "hello");
    await user.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Paste a DOI");
    await user.clear(box);
    await user.type(box, "10.0000/missing");
    await user.click(screen.getByRole("button", { name: "Find" }));
    const form = await screen.findByRole("form", { name: "Type in the paper" });
    await user.type(within(form).getByLabelText("Title"), "My old field notes");
    const spy = vi.spyOn(paperrooms, "create");
    await user.click(within(form).getByRole("button", { name: "Open a room" }));
    expect(spy.mock.calls[0]![0].details).toMatchObject({ title: "My old field notes", authors: [], year: null });
  });

  it("points to a room I already have, and to a connection's room", async () => {
    const user = userEvent.setup();
    render(<OpenRoom />);
    const box = screen.getByLabelText(/Link to the paper/);
    await user.type(box, "10.5555/agora.0101");
    await user.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByRole("link", { name: "Go to the room" })).toHaveAttribute("href", "/paper-rooms/pr_1");
    expect(screen.queryByRole("button", { name: "Open a room" })).toBeNull();
    await user.clear(box);
    await user.type(box, "10.1000/prior");
    await user.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByRole("list", { name: "Rooms you can join" })).toBeInTheDocument();
  });
});

describe("a room", () => {
  it("never sends typed-in details to an AI model unless I switch it on", async () => {
    const spy = vi.spyOn(paperrooms, "create").mockResolvedValue({ id: "r" } as never);
    const user = userEvent.setup();
    render(<OpenRoom />);
    await user.click(screen.getByRole("button", { name: "The paper has no link" }));
    await user.type(screen.getByLabelText(/^Title/), "Unpublished manuscript");
    await user.click(screen.getByRole("button", { name: "Open a room" }));
    expect(spy.mock.calls[0]![0]).toMatchObject({ ai_summary: false, details: { title: "Unpublished manuscript" } });
    await user.click(screen.getByRole("switch", { name: /AI summary/ }));
    await user.click(screen.getByRole("button", { name: "Open a room" }));
    expect(spy.mock.calls[1]![0]).toMatchObject({ ai_summary: true });
  });
  it("labels the AI summary, lets me hide it and put my own words in its place", async () => {
    const user = userEvent.setup();
    const { container } = render(<RoomPage id="pr_1" />);
    expect(await screen.findByRole("heading", { level: 1, name: /Noise-induced/ })).toBeInTheDocument();
    expect(screen.getByText(/Written by AI from the abstract/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Hide for me" }));
    expect(await screen.findByText(/You hid the AI summary/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Write a summary" }));
    await user.type(screen.getByLabelText("Your summary"), "Noise is enough.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Noise is enough.")).toBeInTheDocument();
    expect(screen.getByText("Written by you")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show the AI summary" })).toHaveAttribute("aria-expanded", "false");
  });

  it("never states a citation it could not check as a fact", async () => {
    render(<RoomPage id="pr_1" />);
    const list = await screen.findByRole("list", { name: /wrote or cited/ });
    expect(list).toHaveTextContent("Lin Hao wrote this paper");
    expect(list).toHaveTextContent("Sofia Marin may have cited this paper");
  });

  it("shows the door first: nobody is in before they say so", async () => {
    const user = userEvent.setup();
    const join = vi.spyOn(paperrooms, "join");
    render(<RoomPage id="pr_open" />);
    const button = await screen.findByRole("button", { name: "Join the room" });
    expect(join).not.toHaveBeenCalled();
    await user.click(button);
    expect(await screen.findByRole("link", { name: "Open the chat" })).toBeInTheDocument();
  });

  it("a room that is not mine and one that does not exist look the same", async () => {
    render(<RoomPage id="nope" />);
    expect(await screen.findByText("This room is not open to you")).toBeInTheDocument();
  });

  it("asks before leaving", async () => {
    const user = userEvent.setup();
    render(<RoomPage id="pr_1" />);
    await user.click(await screen.findByRole("button", { name: "Leave the room" }));
    expect(screen.getByRole("group", { name: /Someone else becomes the host/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/paper-rooms"));
  });
});

describe("lists", () => {
  it("my rooms and open rooms", async () => {
    render(<><MyRooms /><NetworkRooms /></>);
    expect(within(await screen.findByRole("list", { name: "My paper rooms" })).getAllByRole("listitem")).toHaveLength(2);
    expect(await screen.findByRole("list", { name: "Rooms my connections opened" })).toHaveTextContent("Lin Hao");
  });
});

describe("journal clubs", () => {
  it("lists my clubs without asking for an id and starts one with times set by hand", async () => {
    const user = userEvent.setup();
    render(<ClubList />);
    expect(await screen.findByRole("link", { name: "Friday papers" })).toHaveAttribute("href", "/paper-rooms/clubs/jc_1");
    await user.click(screen.getByRole("button", { name: "Start a club" }));
    const form = await screen.findByRole("form", { name: "Start a journal club" });
    await user.type(within(form).getByLabelText("Name"), "New club");
    await chooseOption(within(form).getByLabelText("How often"), "monthly", user);
    const spy = vi.spyOn(paperrooms, "createClub");
    await user.click(within(form).getByRole("button", { name: "Start the club" }));
    expect(spy.mock.calls[0]![0]).toMatchObject({ group_id: "g_bayes", name: "New club", cadence: "monthly", auto_schedule: false });
  });

  it("votes, sets and cancels meetings", async () => {
    const user = userEvent.setup();
    const { container } = render(<ClubPage id="jc_1" />);
    const vote = await screen.findByRole("button", { name: /Vote for When hierarchical/ });
    expect(vote).toHaveAttribute("aria-pressed", "false");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(vote);
    await waitFor(() => expect(screen.getByRole("button", { name: /Vote for When hierarchical/ })).toHaveAttribute("aria-pressed", "true"));
    expect(screen.getByRole("link", { name: "Join the video call" })).toHaveAttribute("href", "/meet/journalclub/cs_1");
    await user.click(screen.getByRole("button", { name: "Set another meeting" }));
    const form = await screen.findByRole("form", { name: "Pick a time" });
    const times = await within(form).findByRole("group", { name: /Times that suit/ });
    await user.click(within(times).getAllByRole("button")[0]!);
    const spy = vi.spyOn(paperrooms, "setMeeting");
    await user.click(within(form).getByRole("button", { name: "Set the meeting" }));
    expect(spy).toHaveBeenCalledWith("jc_1", expect.stringMatching(/Z$/), undefined);
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Coming meetings" })).getAllByRole("listitem")).toHaveLength(2));
    await user.click(screen.getAllByRole("button", { name: "Cancel it" })[0]!);
    await user.click(screen.getByRole("button", { name: "Cancel the meeting" }));
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Coming meetings" })).getAllByRole("listitem")).toHaveLength(1));
  });

  it("a member sees no organiser buttons", async () => {
    render(<ClubPage id="jc_2" />);
    expect(await screen.findByText("Agora will plan the next meeting soon.")).toBeInTheDocument();
    for (const name of ["Set a meeting", "Set another meeting", "Settings", "Let Agora pick"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("a missing club says so", async () => {
    render(<ClubPage id="nope" />);
    expect(await screen.findByText("This club is not open to you")).toBeInTheDocument();
  });

  it("reads the picked day and time as the member's own clock", () => {
    expect(new Date(toInstant("2026-07-01", "15:30")).getHours()).toBe(15);
  });
});

it("the reading map says in words what the picture shows", async () => {
  const { container } = render(<ReadingMapPage groupId="g_bayes" />);
  const list = await screen.findByRole("list", { name: "Papers on the map" });
  expect(list).toHaveTextContent("Cites 1, 2");
  expect(list).toHaveTextContent("Written by Lin Hao");
  expect(await axeViolations(container)).toEqual([]);
});
