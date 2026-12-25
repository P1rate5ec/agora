import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { handover } from "@/lib/api/handover";
import { notificationLink } from "@/lib/api/notifications";
import { HandoverPage } from "../handover/HandoverPage";
import { Offers } from "../handover/Offers";
import { ListProject } from "../handover/Projects";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/unfinished-business" }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => setMockMode(null));

describe("a handover", () => {
  it("asks one question at a time, saves, drafts, and files only after the author confirms", async () => {
    const user = userEvent.setup();
    const { id } = await handover.start("g1");
    render(<HandoverPage id={id} />);
    expect(await screen.findByText(/What were you working on/)).toBeInTheDocument();
    expect(screen.queryByText(/Where do the files/)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Question 1 of 6"), "Imaging is half done");
    await user.tab();
    await waitFor(async () => expect((await handover.get(id)).saved_answer).toBe("Imaging is half done"));
    await user.click(screen.getByRole("button", { name: "Save and continue" }));
    expect(await screen.findByLabelText("Question 2 of 6")).toHaveValue("");

    await user.click(screen.getByRole("button", { name: "Make the draft" }));
    const editor = await screen.findByLabelText("Handover document");
    expect((editor as HTMLTextAreaElement).value).toContain("Imaging is half done");
    await user.type(editor, " Ask Lin about the plates.");
    expect(screen.queryByRole("button", { name: "File with the group" })).not.toBeInTheDocument();  // unsaved
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await user.click(await screen.findByRole("button", { name: "File with the group" }));
    expect((await handover.get(id)).filed).toBeNull();
    await user.click(screen.getByRole("button", { name: "Yes, file it" }));
    expect(await screen.findByText(/Filed with/)).toBeInTheDocument();
    expect((await handover.get(id)).filed?.text).toContain("Ask Lin about the plates.");
  });

  it("downloads the document as Markdown", async () => {
    const user = userEvent.setup();
    const { id } = await handover.start("g1");
    await handover.answer(id, 0, "Notes");
    await handover.makeDraft(id);
    URL.createObjectURL = vi.fn(() => "blob:doc");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<HandoverPage id={id} />);
    await user.click(await screen.findByRole("button", { name: "Download as Markdown" }));
    const blob = vi.mocked(URL.createObjectURL).mock.calls[0]![0] as Blob;
    expect(blob.type).toContain("text/markdown");
    expect(click).toHaveBeenCalled();
    click.mockRestore();
  });
});

describe("offers", () => {
  it("shows the terms before they can be accepted, then the project and a contact", async () => {
    const user = userEvent.setup();
    render(<Offers />);
    const mine = await screen.findByRole("region", { name: "Offers for me" });
    expect(await within(mine).findByText(/Second author on the paper/)).toBeInTheDocument();
    expect(within(mine).queryByText("Zebrafish imaging screen")).not.toBeInTheDocument();
    await user.click(within(mine).getByRole("button", { name: "Accept these terms" }));
    await user.click(within(mine).getByRole("button", { name: "Yes, accept" }));
    expect(await within(mine).findByText("Zebrafish imaging screen")).toBeInTheDocument();
    expect(within(mine).getByRole("link", { name: "Lin" })).toHaveAttribute("href", "/profile/u_lin");
  });

  it("offers to finish something from the board", async () => {
    const user = userEvent.setup();
    render(<Offers />);
    await user.click(await screen.findByRole("button", { name: "Offer to finish it" }));
    await user.click(screen.getByRole("button", { name: "Yes, offer" }));
    expect(await screen.findByText("Waiting for the group's terms")).toBeInTheDocument();
  });
});

describe("listing a project", () => {
  it("cannot be sent until the right to offer it is confirmed", async () => {
    const user = userEvent.setup();
    const done = vi.fn();
    render(<ListProject groupId="g1" onDone={done} />);
    await user.type(screen.getByLabelText("Title"), "Screen");
    await user.type(screen.getByLabelText("Credit offered"), "Authorship");
    expect(screen.getByRole("button", { name: "List project" })).toBeDisabled();
    await user.click(screen.getByLabelText(/I may offer this work/));
    await user.click(screen.getByRole("button", { name: "List project" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
  });
});

describe("handover notifications", () => {
  it("open the right screen", () => {
    const n = (kind: string, data: Record<string, unknown> = {}) => notificationLink({ kind, data, source: "agora" } as never);
    expect(n("handover.interview", { interview_id: "h1" })).toBe("/unfinished-business/interviews/h1");
    expect(n("handover.terms")).toBe("/unfinished-business?tab=offers");
    expect(n("handover.ready", { interview_id: "h1" })).toBe("/unfinished-business?tab=documents");
    expect(n("handover.ready", { interview_id: "h1", group_id: "g 1" })).toBe("/unfinished-business?tab=documents&group=g%201");
    expect(n("handover.interest", { group_id: "g1" })).toBe("/unfinished-business?tab=projects&group=g1");
  });
});
