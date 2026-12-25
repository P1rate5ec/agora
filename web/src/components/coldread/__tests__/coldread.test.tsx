import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ColdReadPage from "@/app/(app)/cold-read/page";
import { coldread, type Read } from "@/lib/api/coldread";
import { setMockMode } from "@/lib/api/http";
import { setMockColdread } from "@/lib/api/mock/coldread";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { Reader } from "../Reader";

const nav = vi.hoisted(() => ({ query: "", push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => nav, usePathname: () => "/cold-read", useSearchParams: () => new URLSearchParams(nav.query), useParams: () => ({}) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); nav.query = ""; nav.push.mockClear(); sessionStorage.clear(); });
afterEach(() => { vi.useRealTimers(); });

const at = (query: string) => { nav.query = query; return render(<ColdReadPage />); };
const READ: Read = { assignment_id: "a1", status: "opened", title: "T", text: "Secret abstract", notice: "In confidence.", window_seconds: 60, seconds_left: 60, answer_deadline: "2026-12-05T10:30:00Z",
  questions: { about: "What is this about?", found: "What did they find?", matters: "Why does it matter?", confused: "What confused you?" } };

describe("the 60 seconds", () => {
  it("counts down from what the server says is left, then drops the text and asks", () => {
    vi.useFakeTimers();
    let t = 0;
    const now = () => t;
    render(<Reader read={{ ...READ, seconds_left: 40 }} onDone={() => {}} now={now} />);
    expect(screen.getByRole("timer")).toHaveTextContent("40");
    act(() => { t = 30_000; vi.advanceTimersByTime(300); });
    expect(screen.getByRole("timer")).toHaveTextContent("10");
    act(() => { t = 41_000; vi.advanceTimersByTime(300); });
    expect(screen.queryByText("Secret abstract")).toBeNull();
    expect(screen.getByLabelText("What is this about?")).toBeInTheDocument();
  });

  it("keeps the reader's words over a reload, and never the text", async () => {
    const over = { ...READ, seconds_left: 0, text: "", title: "" };
    const first = render(<Reader read={over} onDone={() => {}} />);
    fireEvent.change(screen.getByLabelText("What is this about?"), { target: { value: "Fungi" } });
    first.unmount();
    expect(JSON.stringify(sessionStorage)).not.toContain("Secret");
    const done = vi.fn();
    const send = vi.spyOn(coldread, "answer").mockResolvedValue({});
    const { container } = render(<Reader read={over} onDone={done} />);
    expect(screen.getByLabelText("What is this about?")).toHaveValue("Fungi");
    expect(await axeViolations(container)).toEqual([]);
    for (const q of ["What did they find?", "Why does it matter?", "What confused you?"]) fireEvent.change(screen.getByLabelText(q), { target: { value: "no idea" } });
    await userEvent.click(screen.getByRole("button", { name: "Send to the author" }));
    // Not thanked by name unless they ticked it.
    expect(send).toHaveBeenCalledWith("a1", { about: "Fungi", found: "no idea", matters: "no idea", confused: "no idea" }, false);
    await vi.waitFor(() => expect(done).toHaveBeenCalled());
    expect(sessionStorage.length).toBe(0);
  });
});

describe("Read", () => {
  it("opens an invitation only after a yes", async () => {
    const { container } = at("");
    const open = vi.spyOn(coldread, "open");
    await userEvent.click(await screen.findByRole("button", { name: "Read it now" }));
    expect(open).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByRole("timer")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("goes on with an opened read after a reload, without opening it again", async () => {
    setMockColdread({ openedSecondsAgo: 90 });
    const open = vi.spyOn(coldread, "open");
    at("");
    await userEvent.click(await screen.findByRole("button", { name: "Answer the four questions" }));
    expect(await screen.findByLabelText("What is this about?")).toBeInTheDocument();
    expect(open).not.toHaveBeenCalled();
  });

  it("pausing hands invitations back", async () => {
    at("");
    await screen.findByRole("button", { name: "Read it now" });
    await userEvent.click(screen.getByRole("switch", { name: "Ask me to read abstracts" }));
    expect(await screen.findByText("Nothing to read right now")).toBeInTheDocument();
  });
});

describe("My abstracts", () => {
  it("hands one in once it is long enough", async () => {
    const { container } = at("tab=mine");
    expect(await screen.findByRole("link", { name: "Soil fungi route nitrogen to seedlings" })).toHaveAttribute("href", "/cold-read?abstract=crs_1");
    const send = await screen.findByRole("button", { name: "Ask 4 readers" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "New" } });
    fireEvent.change(screen.getByLabelText("Abstract"), { target: { value: "a".repeat(220) } });
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(send);
    await vi.waitFor(() => expect(nav.push).toHaveBeenCalledWith(expect.stringMatching(/^\/cold-read\?abstract=crs_new/)));
  });

  it("shows readings beside the abstract, thanks by name only where the reader agreed, and reports", async () => {
    const { container } = at("abstract=crs_1");
    const one = await screen.findByRole("article", { name: "Reader 1" });
    expect(screen.getByText("3 people have opened it. Never more than 6 can.")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(within(one).getByRole("button", { name: "This helped" }));
    expect(within(one).getByText(/They see your name/)).toBeInTheDocument();
    const two = screen.getByRole("article", { name: "Reader 2" });
    await userEvent.click(within(two).getByRole("button", { name: "This helped" }));
    expect(await within(two).findByText("You said this helped.")).toBeInTheDocument();
    await userEvent.click(within(two).getByRole("button", { name: "Report" }));
    await userEvent.click(within(two).getByRole("button", { name: "Send report" }));
    await vi.waitFor(() => expect(screen.queryByRole("article", { name: "Reader 2" })).toBeNull());
  });

  it("labels the AI reader, and hides it when there is no AI", async () => {
    const first = at("abstract=crs_1");
    await userEvent.click(await screen.findByRole("button", { name: "Ask an AI reader" }));
    expect(await screen.findByText("AI, not a person")).toBeInTheDocument();
    first.unmount();
    setMockColdread({ aiReady: false });
    at("abstract=crs_1");
    await screen.findByRole("article", { name: "Reader 1" });
    expect(screen.queryByText("An AI reader")).toBeNull();
  });
});
