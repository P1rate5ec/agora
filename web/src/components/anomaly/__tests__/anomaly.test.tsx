import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { anomaly } from "@/lib/api/anomaly";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { clearQueryCache } from "@/lib/queryCache";
import { Drawer } from "../Drawer";
import { clearDraft, readCopy } from "../draft";
import { Editor } from "../Editor";
import { EntryView } from "../EntryView";
import { MatchView } from "../MatchView";

const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace }), usePathname: () => "/anomaly-drawer" }));

beforeEach(() => { setMockMode(true); resetMock(); clearQueryCache(); clearDraft(); push.mockReset(); replace.mockReset(); });
afterEach(() => { vi.restoreAllMocks(); setMockMode(null); });

async function fillFacts(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("What you studied"), "Zebrafish embryos");
  await user.type(screen.getByLabelText("What you measured"), "Heart rate");
  await user.type(screen.getByLabelText("How you measured it"), "Microscope videos");
  await user.click(screen.getByLabelText("Higher, or more than expected"));
  await user.type(screen.getByLabelText("What you expected"), "Slower beats");
  await user.type(screen.getByLabelText("What you saw"), "Beats sped up in cold water");
}

describe("the drawer", () => {
  it("lists own results and the group's apart, without codes or ids", async () => {
    render(<Drawer tab="drawer" />);
    const mine = await screen.findByRole("list", { name: "My results" });
    expect(within(mine).getByText("Cold water puzzle")).toBeInTheDocument();
    expect(within(mine).queryByText("Diatom culture")).toBeNull();
    expect(screen.getByText("Diatom culture")).toBeInTheDocument();
    expect(screen.getByText("Words kept on your device")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/hash_only|an_1|g_plankton|undefined|null/);
  });
  it("counts the matches that need an answer", async () => {
    render(<Drawer tab="matches" />);
    expect(await screen.findByText("Needs your answer")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Matches/ })).toHaveTextContent("1");
  });
  it("invites to log the first result when empty", async () => {
    vi.spyOn(anomaly, "entries").mockResolvedValue([]);
    render(<Drawer tab="drawer" />);
    expect(await screen.findByText("Your drawer is empty")).toBeInTheDocument();
  });
  it("offers another try when loading fails", async () => {
    vi.spyOn(anomaly, "entries").mockRejectedValue(new Error("No connection"));
    render(<Drawer tab="drawer" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("No connection");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("logging a result", () => {
  it("says what is missing and goes to the first gap", async () => {
    const create = vi.spyOn(anomaly, "create");
    const user = userEvent.setup();
    render(<Editor />);
    await user.click(await screen.findByRole("button", { name: "Put it in the drawer" }));
    expect(screen.getByText("Say what you studied.")).toBeInTheDocument();
    expect(screen.getByText("Pick the choice that fits best.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("What you studied")).toHaveFocus());
    expect(create).not.toHaveBeenCalled();
  });
  it("sends the facts and opens the entry", async () => {
    const create = vi.spyOn(anomaly, "create");
    const user = userEvent.setup();
    render(<Editor />);
    await fillFacts(user);
    await user.click(screen.getByRole("switch", { name: "Compare with other people's results" }));
    await user.click(screen.getByRole("button", { name: "Put it in the drawer" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/anomaly-drawer/an_10"));
    expect(create.mock.calls[0]![0]).toMatchObject({ mode: "server", system: "Zebrafish embryos", quantity: "Heart rate", direction: "up", seek_match: false, group_id: null });
  });
  it("offers comparing by meaning only when the server can do it", async () => {
    const { unmount } = render(<Editor />);
    await screen.findByLabelText("What you studied");
    expect(screen.queryByRole("switch", { name: /meaning/ })).toBeNull();
    unmount();
    clearQueryCache();
    const options = await anomaly.options();
    vi.spyOn(anomaly, "options").mockResolvedValue({ ...options, meaning: true });
    render(<Editor />);
    expect(await screen.findByRole("switch", { name: "Also compare the meaning of my sentences" })).not.toBeChecked();
  });
  it("keeps the words on the device when asked, and hands over the only copy", async () => {
    const create = vi.spyOn(anomaly, "create");
    const user = userEvent.setup();
    render(<Editor />);
    await fillFacts(user);
    await user.type(screen.getByLabelText("Private notes (optional)"), "secret notebook line");
    await user.click(screen.getByRole("switch", { name: "Keep my words on this device" }));
    await user.click(screen.getByRole("button", { name: "Put it in the drawer" }));
    expect(screen.getByText("Give it a name, so that you can find it again.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Name of this entry"), "Notebook 5");
    await user.click(screen.getByRole("button", { name: "Put it in the drawer" }));
    expect(await screen.findByRole("heading", { name: "Now save your copy" })).toBeInTheDocument();
    const sent = create.mock.calls[0]![0];
    expect(sent.mode).toBe("hash_only");
    expect(sent.signature!.words.system.length).toBeGreaterThan(0);
    expect(JSON.stringify(sent)).not.toMatch(/zebrafish|heart|secret|cold|microscope|slower/i);
    expect(push).not.toHaveBeenCalled();
  });
  it("shows the server's reason when it refuses", async () => {
    vi.spyOn(anomaly, "create").mockRejectedValue(new Error("This is too general to compare."));
    const user = userEvent.setup();
    render(<Editor />);
    await fillFacts(user);
    await user.click(screen.getByRole("button", { name: "Put it in the drawer" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("too general");
    expect(screen.getByLabelText("What you studied")).toHaveValue("Zebrafish embryos");
  });
  it("reads a saved copy back and refuses other files", () => {
    expect(readCopy(JSON.stringify({ entry: { system: "yeast", label: "a", odd: 1 } }))).toMatchObject({ system: "yeast", label: "a", method: "" });
    expect(readCopy("{}")).toBeNull();
    expect(readCopy("not json")).toBeNull();
  });
});

describe("one entry", () => {
  it("shows hints and asks before deleting", async () => {
    const remove = vi.spyOn(anomaly, "remove");
    const user = userEvent.setup();
    render(<EntryView id="an_2" />);
    expect(await screen.findByText(/sounds like "higher"/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(remove).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Delete it" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/anomaly-drawer"));
    expect(remove).toHaveBeenCalledWith("an_2");
  });
  it("cannot be changed by another group member", async () => {
    render(<EntryView id="an_4" />);
    expect(await screen.findByText(/Logged by Grace Lee/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Change" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });
  it("saves changes", async () => {
    const update = vi.spyOn(anomaly, "update");
    const user = userEvent.setup();
    render(<Editor id="an_1" />);
    const seen = await screen.findByLabelText("How big the surprise was (optional)");
    await user.clear(seen);
    await user.type(seen, "2 times");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/anomaly-drawer/an_1"));
    expect(update.mock.calls[0]![1]).toMatchObject({ magnitude: "2 times", system: "Zebrafish embryos, 2 days old" });
  });
  it("changes only the name of a scrambled entry when no facts are written", async () => {
    const update = vi.spyOn(anomaly, "update");
    const user = userEvent.setup();
    render(<Editor id="an_3" />);
    const name = await screen.findByLabelText("Name of this entry");
    await user.clear(name);
    await user.type(name, "Page 12");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(update).toHaveBeenCalledWith("an_3", { label: "Page 12", seek_match: true }));
  });
});

describe("a match", () => {
  it("goes from pen names to real names, each only after this member asks", async () => {
    const user = userEvent.setup();
    render(<MatchView id="am_1" />);
    expect(await screen.findByText("Which way the result went")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Curious Heron|Grace/);
    await user.click(screen.getByRole("button", { name: "Yes, introduce us" }));
    expect(await screen.findByRole("heading", { name: "Meet Curious Heron" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Grace/);
    await user.click(screen.getByRole("button", { name: "Share my name" }));
    expect(await screen.findByRole("heading", { name: "This is Grace Lee" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open their profile" })).toHaveAttribute("href", "/profile/u_grace");
    expect(document.body.textContent).not.toMatch(/u_grace/);
  });
  it("lets a no become a yes, and says that a no is not told", async () => {
    const user = userEvent.setup();
    render(<MatchView id="am_1" />);
    await user.click(await screen.findByRole("button", { name: "No thanks" }));
    expect(await screen.findByText(/The other person is not told/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yes, introduce us after all" })).toBeInTheDocument();
  });
  it("does not say what the other side answered while waiting", async () => {
    render(<MatchView id="am_2" />);
    expect(await screen.findByRole("heading", { name: "You said yes" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Report" })).toBeNull();
  });
  it("can be reported and ended", async () => {
    const report = vi.spyOn(anomaly, "report");
    const user = userEvent.setup();
    render(<MatchView id="am_1" />);
    await user.click(await screen.findByRole("button", { name: "Yes, introduce us" }));
    await user.click(await screen.findByRole("button", { name: "Report" }));
    await user.click(screen.getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(/moderators will review/)).toBeInTheDocument();
    expect(report).toHaveBeenCalledWith("am_1", "spam", "");
    await user.click(screen.getByRole("button", { name: "End this match" }));
    await user.click(screen.getByRole("button", { name: "End it" }));
    expect(await screen.findByRole("heading", { name: "This match has ended" })).toBeInTheDocument();
  });
  it("opens from its notification", () => {
    const n = { id: "n", kind: "anomaly.match", title: "", data: { match_id: "am 1" } } as unknown as Notification;
    expect(notificationLink(n)).toBe("/anomaly-drawer/matches/am%201");
  });
});

describe("wire format", () => {
  it("uses the server's routes", async () => {
    setMockMode(false);
    const f = vi.fn<(u: string, i?: RequestInit) => Promise<Response>>(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", f);
    await anomaly.shareName("m 1", true);
    await anomaly.update("e1", { label: "x" });
    expect(f.mock.calls[0]![0]).toMatch(/\/v1\/anomaly\/matches\/m%201\/share-name$/);
    expect(JSON.parse(String(f.mock.calls[0]![1]!.body))).toEqual({ share: true });
    expect(f.mock.calls[1]![1]!.method).toBe("PATCH");
    vi.unstubAllGlobals();
  });
});
