import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { labrefs } from "@/lib/api/labrefs";
import { setLabrefsFreeText } from "@/lib/api/mock/labrefs";
import { resetMock } from "@/lib/api/mock/router";
import { setMockMode } from "@/lib/api/http";
import { axeViolations } from "@/test/axe";
import { AskedTab, MyLabs } from "../AskedTab";
import { ConversationPage } from "../ConversationPage";
import { LabPage } from "../LabPage";
import { AskTab } from "../Labs";
import { StaffReports } from "../StaffReports";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: push }), usePathname: () => "/references", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); push.mockReset(); });

describe("asking", () => {
  it("lists labs and my questions without a number of people asked", async () => {
    const { container } = render(<AskTab />);
    const mine = await screen.findByRole("list", { name: "Labs I asked about" });
    expect(within(mine).getByRole("link", { name: "Amber Fox" })).toHaveAttribute("href", "/references/conversations/th_1");
    expect(mine).not.toHaveTextContent(/people asked|declined/i);
    expect(await screen.findByRole("link", { name: "Tan Lab" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("asks only after the rules were read, and only where the server allows it", async () => {
    const user = userEvent.setup();
    vi.spyOn(labrefs, "availability").mockResolvedValueOnce({ inquiry_allowed: true, reason: "" });
    const { unmount } = render(<LabPage id="lab_3" />);
    const ask = await screen.findByRole("button", { name: "Ask about this lab" });
    expect(ask).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this/ }));
    await user.click(ask);
    await waitFor(() => expect(push).toHaveBeenCalledWith("/references"));
    unmount();
    render(<LabPage id="lab_1" />);
    expect(await screen.findByText(/You can ask again after 90 days/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask about this lab" })).toBeNull();
  });

  it("explains a claim that could not be checked", async () => {
    const user = userEvent.setup();
    const { container } = render(<LabPage id="lab_3" />);
    await user.click(await screen.findByRole("radio", { name: /A job on my ORCID record/ }));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("radio", { name: "I work there now" }));
    expect(screen.getByRole("switch", { name: "People may ask me" })).not.toBeChecked();  // current members choose it themselves
    await user.click(screen.getByRole("button", { name: "Check and sign up" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not check this");
  });
});

describe("answering", () => {
  it("warns first, then takes only the answers given", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<AskedTab />);
    expect(await screen.findByText(/address at the lab.s own institution/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Answer" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(/How you write is recognisable/);
    const go = within(dialog).getByRole("button", { name: "Go to the questions" });
    expect(go).toBeDisabled();
    await user.click(within(dialog).getByRole("checkbox"));
    await user.click(go);
    await waitFor(() => expect(push).toHaveBeenCalled());
    const href = String(push.mock.calls[0]![0]);
    unmount();
    const { container } = render(<ConversationPage id={href.split("/").pop()!} />);
    const save = await screen.findByRole("button", { name: "Save my answers" });
    expect(save).toBeDisabled();
    const hours = screen.getByRole("radiogroup", { name: /expected hours/ });
    await user.click(within(hours).getByRole("radio", { name: "2" }));
    expect(await axeViolations(container)).toEqual([]);
    const spy = vi.spyOn(labrefs, "answer");
    await user.click(save);
    expect(spy.mock.calls[0]![1]).toEqual({ hours: 2 });
    expect(await screen.findByRole("button", { name: "Take back my answers" })).toBeInTheDocument();
  });

  it("declines quietly", async () => {
    const user = userEvent.setup();
    render(<AskedTab />);
    await user.click(await screen.findByRole("button", { name: "No thanks" }));
    await user.click(screen.getByRole("button", { name: "Decline" }));
    expect(await screen.findByText("No questions right now")).toBeInTheDocument();
  });

  it("my labs: switch off and remove", async () => {
    const user = userEvent.setup();
    render(<MyLabs />);
    const on = await screen.findByRole("switch", { name: "People may ask me" });
    await user.click(on);
    await waitFor(() => expect(screen.getByRole("switch", { name: "People may ask me" })).not.toBeChecked());
    await user.click(screen.getByRole("button", { name: "Remove" }));
    await user.click(screen.getAllByRole("button", { name: "Remove" })[0]!);
    expect(await screen.findByText("You have not signed up for a lab")).toBeInTheDocument();
  });
});

describe("a conversation", () => {
  it("shows left-out questions as left out and no message box while that switch is off", async () => {
    render(<ConversationPage id="th_1" />);
    const answers = await screen.findByLabelText("Answers");
    expect(answers).toHaveTextContent("Left out");
    expect(screen.queryByRole("form", { name: "Write a message" })).toBeNull();
  });

  it("allows messages once switched on", async () => {
    setLabrefsFreeText(true);
    const user = userEvent.setup();
    render(<ConversationPage id="th_1" />);
    await user.type(await screen.findByLabelText("Message"), "What helped most?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("What helped most?")).toBeInTheDocument();
  });

  it("can be reported and ended", async () => {
    const user = userEvent.setup();
    render(<ConversationPage id="th_1" />);
    await user.click(await screen.findByRole("button", { name: "Report" }));
    const spy = vi.spyOn(labrefs, "report");
    await user.click(await screen.findByRole("button", { name: "Send the report" }));
    expect(spy).toHaveBeenCalledWith("th_1", { reason: "harassment", details: "", close: true });
    expect(await screen.findByText(/has ended and will be deleted/)).toBeInTheDocument();
  });

  it("a missing one says so", async () => {
    render(<ConversationPage id="nope" />);
    expect(await screen.findByText("This conversation is not here")).toBeInTheDocument();
  });
});

it("staff need a reason before they can read a reported conversation", async () => {
  const user = userEvent.setup();
  const { container } = render(<StaffReports />);
  const read = await screen.findByRole("button", { name: "Read it" });
  expect(read).toBeDisabled();
  await user.type(screen.getByLabelText("Your reason"), "Checking a report");
  await user.click(read);
  expect(await screen.findByText("The asker · ", { exact: false })).toBeInTheDocument();
  expect(await axeViolations(container)).toEqual([]);
});

it("notifications open the right screen", () => {
  const n = (kind: string, data: Record<string, unknown> = {}) => ({ kind, data, source: "agora" }) as unknown as Notification;
  expect(notificationLink(n("labrefs.update", { link: "/references" }))).toBe("/references");
  expect(notificationLink(n("club_session_moved", { link: "/paper-rooms/clubs/c1" }))).toBe("/paper-rooms/clubs/c1");
  expect(notificationLink(n("club_session_cancelled"))).toBe("/paper-rooms?tab=clubs");
});
