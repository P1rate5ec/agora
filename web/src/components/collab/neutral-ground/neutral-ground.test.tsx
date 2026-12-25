import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import api from "@/lib/__tests__/fixtures/openapi.json";
import { validate, type OpenApi, type Schema } from "@/lib/__tests__/openapiCheck";
import { ApiError, http, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { ng, type Room } from "./client";
import { NeutralGround } from "./NeutralGround";
import { fileSize, logText, nextStep, roomName } from "./words";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/neutral-ground", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { resetMock(); setMockMode(true); push.mockClear(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

const openRoom = async (id = "ng_open") => {
  const view = render(<NeutralGround roomId={id} />);
  await screen.findByRole("heading", { level: 2, name: /and/ });
  return view;
};
const part = (name: string) => screen.getByRole("region", { name });
const confirm = async (user: ReturnType<typeof userEvent.setup>, inside: HTMLElement, label: string | RegExp, yes: string | RegExp) => {
  await user.click(within(inside).getByRole("button", { name: label }));
  await user.click(within(within(inside).getByRole("group", { name: /\?/ })).getByRole("button", { name: yes }));
};

describe("rooms", () => {
  it("lists rooms, says what needs me, keeps past ones apart and is honest about the server", async () => {
    const { container } = render(<NeutralGround roomId={null} />);
    expect(await screen.findByText("Needs your answer")).toBeInTheDocument();
    expect(screen.getByText("A program needs your approval")).toBeInTheDocument();
    expect(screen.getByText("Past rooms (1)")).toBeInTheDocument();
    expect(screen.getByText(/does not keep them from the people who run this Agora server/)).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/ng_open|sha256|manifest|JSON/i);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows an error with a retry, and an empty state", async () => {
    const spy = vi.spyOn(ng, "rooms").mockRejectedValueOnce(new ApiError(503, "Not reachable")).mockResolvedValue([]);
    render(<NeutralGround roomId={null} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Not reachable");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No open rooms")).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("says so when the feature is switched off", async () => {
    vi.spyOn(ng, "rooms").mockRejectedValue(new ApiError(404, "feature not enabled"));
    render(<NeutralGround roomId={null} />);
    expect(await screen.findByText(/not enabled on this server/)).toBeInTheDocument();
  });

  it("proposes a room to a public group picked from a list, approvals on by default", async () => {
    const user = userEvent.setup();
    const send = vi.spyOn(ng, "propose");
    const { container } = render(<NeutralGround roomId={null} />);
    await user.click(await screen.findByRole("button", { name: "Propose a room" }));
    await screen.findByRole("radio", { name: /Reef Ecology/ });
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Send the proposal" }));
    expect(await screen.findByText("Choose the other group.")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /Reef Ecology/ }));
    await user.click(screen.getByRole("button", { name: "Send the proposal" }));
    expect(await screen.findByText(/Say what the room is for/)).toBeInTheDocument();
    expect(send).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("What is the room for?"), "Count shared sites");
    await user.click(screen.getByRole("button", { name: "Send the proposal" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/neutral-ground\?room=/)));
    expect(send).toHaveBeenCalledWith({ group_a_id: "g_bayes", group_b_id: "g_reef", purpose: "Count shared sites", ttl_days: 14, run_approval: true });
  });

  it("invites a connected person for a private group, and warns when approvals are switched off", async () => {
    const user = userEvent.setup();
    const send = vi.spyOn(ng, "propose");
    render(<NeutralGround roomId={null} />);
    await user.click(await screen.findByRole("button", { name: "Propose a room" }));
    await user.click(await screen.findByRole("radio", { name: "A person I know" }));
    await chooseOption(await screen.findByRole("combobox", { name: "The person" }), "u_lin", user);
    await user.type(screen.getByLabelText("What is the room for?"), "Private comparison");
    await user.click(screen.getByRole("switch", { name: /Both groups approve every program/ }));
    expect(screen.getByText(/can run any program on both groups’ files/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send the proposal" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith(expect.objectContaining({ invite_user_id: "u_lin", run_approval: false })));
    expect(send.mock.calls[0]![0]).not.toHaveProperty("group_b_id");
  });
});

describe("a proposal", () => {
  it("the invited person chooses a group and opens the room", async () => {
    const user = userEvent.setup();
    const { container } = await openRoom("ng_invite");
    await user.click(await screen.findByRole("button", { name: "Accept and open the room" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose which of your groups takes part");
    expect(await axeViolations(container)).toEqual([]);
    await chooseOption(screen.getByRole("combobox", { name: /Which of your groups/ }), "g_bayes", user);
    await user.click(screen.getByRole("button", { name: "Accept and open the room" }));
    expect(await screen.findByRole("region", { name: "Files" })).toBeInTheDocument();
  });

  it("declining needs a second click and goes back to the list", async () => {
    const user = userEvent.setup();
    const { container } = await openRoom("ng_invite");
    await screen.findByRole("combobox");
    await confirm(user, container, "Decline", "Decline");
    await waitFor(() => expect(push).toHaveBeenCalledWith("/neutral-ground"));
  });

  it("says plainly that programs run without approval when the proposal asks for that", async () => {
    const r = await ng.room("ng_invite");
    vi.spyOn(ng, "room").mockResolvedValue({ ...r, run_approval: false });
    await openRoom("ng_invite");
    expect(screen.getByText(/Accept only if you want that/)).toBeInTheDocument();
  });

  it("a room that is not mine is not an error page", async () => {
    render(<NeutralGround roomId="nope" />);
    expect(await screen.findByText("This room is not open to you")).toBeInTheDocument();
  });
});

describe("an open room", () => {
  it("reads and approves a program, signs its result, downloads it", async () => {
    const user = userEvent.setup();
    URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const { container } = await openRoom();
    expect(await axeViolations(container)).toEqual([]);
    expect(part("Programs")).toHaveTextContent("shared = len(ids(");
    await confirm(user, part("Programs"), "Approve and run", "Approve and run");
    await waitFor(() => expect(within(part("Programs")).getAllByText("Finished")).toHaveLength(2));
    const card = within(part("Results")).getAllByRole("listitem").find((li) => li.textContent!.includes("years both groups"))!;
    expect(card).toHaveTextContent("Still to sign: your group");
    await confirm(user, card, "Sign", "Sign");
    await user.click(await within(part("Results")).findByRole("button", { name: "Download result.txt" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
  });

  it("declines a program, and shows a refusal of the server", async () => {
    const user = userEvent.setup();
    vi.spyOn(ng, "declineRun").mockRejectedValueOnce(new ApiError(409, "run is running"));
    await openRoom();
    await confirm(user, part("Programs"), "Decline", "Decline");
    expect(await within(part("Programs")).findByRole("alert")).toHaveTextContent("run is running");
    await confirm(user, part("Programs"), "Decline", "Decline");
    expect(await screen.findByText("Declined and out of date (1)")).toBeInTheDocument();
  });

  it("adds a file: lists its fingerprint first, then sends it; the old proposal is out of date", async () => {
    const user = userEvent.setup();
    const list = vi.spyOn(ng, "list"), bring = vi.spyOn(ng, "bring");
    await openRoom();
    await user.upload(screen.getByLabelText("Add files"), new File(["id\n1\n"], "my sites (1).csv"));
    expect(screen.getByText("In the room: my_sites_1_.csv")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add this file to the room" }));
    expect(await within(part("Files")).findByText("my_sites_1_.csv")).toBeInTheDocument();
    expect(list.mock.calls[0]![2]).toEqual([{ name: "my_sites_1_.csv", sha256: expect.stringMatching(/^[0-9a-f]{64}$/), name_shared: true }]);
    expect(bring).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Declined and out of date (1)")).toBeInTheDocument();
  });

  it("refuses a file that is too big or empty before sending, and removes one after a second click", async () => {
    const user = userEvent.setup();
    const list = vi.spyOn(ng, "list");
    await openRoom();
    const big = new File(["x"], "big.csv");
    Object.defineProperty(big, "size", { value: 5_000_000 });
    await user.upload(screen.getByLabelText("Add files"), big);
    expect(screen.getByRole("alert")).toHaveTextContent("big.csv is too big: one file may be 1 MB");
    await user.upload(screen.getByLabelText("Add files"), new File([], "none.csv"));
    expect(screen.getByRole("alert")).toHaveTextContent("none.csv is empty");
    expect(screen.getByRole("button", { name: /to the room$/ })).toBeDisabled();
    expect(list).not.toHaveBeenCalled();
    await confirm(user, part("Files"), "Remove stations.csv", "Remove");
    await waitFor(() => expect(screen.queryByText("stations.csv")).not.toBeInTheDocument());
  });

  it("proposes a program from the example with named result files", async () => {
    const user = userEvent.setup();
    const send = vi.spyOn(ng, "proposeRun");
    const { container } = await openRoom();
    await user.click(screen.getByRole("button", { name: "Propose a program" }));
    await user.click(screen.getByRole("button", { name: "Send for approval" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Say in one sentence");
    await user.click(screen.getByRole("button", { name: "Start from an example" }));
    const code = (screen.getByLabelText("The program (Python)") as HTMLTextAreaElement).value;
    expect(code).toContain('"/in/a/stations.csv"');
    expect(code).toContain('"/in/b/sites.csv"');
    const out = screen.getByRole("textbox", { name: "Result file 1" });
    await user.clear(out);
    await user.type(out, "../x");
    await user.click(screen.getByRole("button", { name: "Send for approval" }));
    expect(screen.getByRole("alert")).toHaveTextContent("cannot be a file name here");
    expect(await axeViolations(container)).toEqual([]);
    await user.clear(out);
    await user.type(out, "count.txt");
    await user.click(screen.getByRole("button", { name: "Send for approval" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("ng_open", expect.objectContaining({ output_files: ["count.txt"], timeout_s: 600, program: code })));
    expect(await screen.findByText(/Your group approved it/)).toBeInTheDocument();
  });

  it("wipes only after a second click, then offers nothing more", async () => {
    const user = userEvent.setup();
    const wipe = vi.spyOn(ng, "wipe");
    await openRoom();
    await user.click(screen.getByRole("button", { name: "Wipe now" }));
    expect(wipe).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Wipe it" }));
    expect(await screen.findByText("This room is gone")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Propose a program" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Add files")).not.toBeInTheDocument();
  });

  it("a member who is no admin sees no decisions; the log names the other group, not its people", async () => {
    const r = await ng.room("ng_open");
    vi.spyOn(ng, "room").mockResolvedValue({ ...r, decides_for: null, i_am_admin: false, waiting_for_me: [] });
    const user = userEvent.setup();
    await openRoom();
    for (const name of ["Approve and run", "Sign", "Wipe now", "Propose a program"]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    expect(screen.getByText(/Only an admin of your group can propose or approve programs/)).toBeInTheDocument();
    await user.click(screen.getByText("Log: what happened in this room"));
    expect(await screen.findByText("Open Climate Data Circle put a file into the room")).toBeInTheDocument();
  });
});

describe("a room another part of Agora opened", () => {
  it("can be followed and wiped here, and nothing else", async () => {
    const r = await ng.room("ng_open");
    vi.spyOn(ng, "room").mockResolvedValue({ ...r, managed: true, decides_for: null, waiting_for_me: [] });
    await openRoom();
    expect(screen.getByText("Continue where you agreed on this room")).toBeInTheDocument();
    for (const name of ["Approve and run", "Sign", "Propose a program"]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Add files")).not.toBeInTheDocument();
    expect(screen.queryByText("Have both groups sign another file")).not.toBeInTheDocument();
    expect(screen.queryByText(/Only an admin of your group can/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Wipe now" })).toBeInTheDocument();
  });
});

describe("words", () => {
  it("makes names the room accepts and sizes people read", () => {
    expect(roomName("Résumé données.csv")).toBe("Resume_donnees.csv");
    expect(roomName("..")).toBe("file");
    expect(fileSize(1_048_576)).toBe("1 MB");
  });
  it("says who must act", async () => {
    const r = await ng.room("ng_open");
    const calm: Room = { ...r, waiting_for_me: [], exports: [] };
    expect(nextStep(r, []).title).toBe("A program needs your approval");
    expect(nextStep({ ...calm, staged_counts: {} }, []).title).toBe("Add your group’s files");
    expect(nextStep({ ...calm, staged_counts: { g_bayes: 1 } }, []).title).toBe("Waiting for files from Open Climate Data Circle");
    expect(nextStep({ ...calm, status: "wiping" }, []).mine).toBe(false);
    expect(logText(r, { actor_id: "system", group_id: null, action: "wiped", data: { reason: "expired" }, at: "" })).toMatch(/end date/);
  });
});

it("every request matches the API", async () => {
  const spec = api as unknown as OpenApi;
  const calls: [string, string, unknown][] = [];
  for (const m of ["get", "post", "del"] as const) vi.spyOn(http, m).mockImplementation(async (p: string, arg?: unknown) => { calls.push([m === "del" ? "delete" : m, p, arg]); return {} as never; });
  vi.spyOn(http, "upload").mockImplementation(async (p: string) => { calls.push(["post", p, undefined]); return {} as never; });
  await ng.rooms(); await ng.room("s"); await ng.propose({ group_a_id: "a", group_b_id: "b", purpose: "p", ttl_days: 3, run_approval: true });
  await ng.accept("s"); await ng.accept("s", "g"); await ng.cancel("s"); await ng.list("s", "g", [{ name: "n", sha256: "a".repeat(64), name_shared: false }]);
  await ng.bring("s", "g", "n.csv", new Blob(["x"])); await ng.removeFile("s", "i"); await ng.runs("s");
  await ng.proposeRun("s", { program: "x", args: ["1"], summary: "s", timeout_s: 60, output_files: ["r.txt"] }); await ng.approveRun("r"); await ng.declineRun("r");
  await ng.askExport("s", "n", "a".repeat(64), ""); await ng.sign("e"); await ng.decline("e"); await ng.wipe("s"); await ng.log("s");
  expect(calls).toHaveLength(Object.keys(ng).length + 1);
  for (const [method, full, arg] of calls) {
    const [path, qs] = full.split("?");
    const key = Object.keys(spec.paths).filter((k) => new RegExp(`^${k.replace(/\{[^}]+\}/g, "[^/]+")}$`).test(`/v1${path}`) && spec.paths[k]![method])
      .sort((a, b) => a.split("{").length - b.split("{").length)[0];
    expect(key, `${method} ${full}`).toBeDefined();
    const op = spec.paths[key!]![method]!;
    const known = (op.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name);
    const sent = [...new URLSearchParams(qs).keys(), ...(method === "get" ? Object.keys(arg ?? {}) : [])];
    expect(sent.filter((k) => !known.includes(k)), full).toEqual([]);
    if (method === "get") continue;
    const schema = op.requestBody?.content["application/json"]?.schema as Schema | undefined;
    if (schema) expect(validate(spec, schema, arg), full).toEqual([]);
    else expect(arg, full).toBeUndefined();
  }
});
