import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { outsideTesters } from "@/lib/api/outsidetesters";
import { packTarget } from "@/lib/outsidetesters";
import { NewProgramme } from "../outsidetesters/NewProgramme";
import { MyProgrammes, OpenProgrammes } from "../outsidetesters/ProgrammeLists";
import { evidenceLine } from "../outsidetesters/words";
import { ProgrammePage } from "../outsidetesters/ProgrammePage";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/outside-testers", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); sessionStorage.clear(); setMockMode(true); resetMock(); });
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const id = async (role: "owned" | "testing" | "arbitrating") => (await outsideTesters.mine())[role][0]!.id;

describe("Outside Testers", () => {
  it("names what Agora checked about a tester in words", () => {
    expect(evidenceLine("paper:10.5555/x.1")).toEqual({ text: "Published work 10.5555/x.1", doi: "10.5555/x.1" });
    expect(evidenceLine("paper:Rain gauges")).toEqual({ text: "Published work: Rain gauges" });
    expect(evidenceLine("badge:field:hydrology").text).toBe("Verified skills in hydrology");
  });
  it("shows each role's programmes with what waits for me", async () => {
    render(<MyProgrammes onBrowse={() => {}} />);
    expect(await screen.findByRole("list", { name: "I decide" })).toHaveTextContent("You are asked to be the arbiter");
    expect(screen.getByRole("list", { name: "My groups" })).toHaveTextContent("1 finding waits for your answer");
    expect(screen.getByRole("list", { name: "I test" })).toHaveTextContent("you can ask the arbiter");
  });
  it("creates a programme with a chosen arbiter; without one it says so", async () => {
    const user = userEvent.setup(), done = vi.fn(), create = vi.spyOn(outsideTesters, "create");
    render(<NewProgramme onCreated={done} />);
    for (const [l, v] of [["Title", "Units"], ["Name and version of the system", "calc 1"], ["Field testers must know", "Hydrology"], ["What testers may try", "Sums"], ["What counts as a finding", "A wrong sum"], ["Rules", "Be fair"]] as const)
      await user.type(await screen.findByLabelText(l), v);
    await user.click(await button("Create the programme"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose an arbiter");
    await user.click(await button("Choose Sofía Ramírez"));
    await user.click(await button("Create the programme"));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(create.mock.calls[0]![0]).toMatchObject({ owner_group_id: "g_bayes", arbiter_id: "u_sofia", triage_days: 14, disclosure_days: 90, bounty_table: {} });
  });
  it("a tester asks in the room (labelled as practice) and attaches the exact answer to a finding", async () => {
    const user = userEvent.setup(), submit = vi.spyOn(outsideTesters, "submitFinding");
    render(<ProgrammePage id={await id("testing")} />);
    await user.click(await screen.findByRole("tab", { name: "Room" }));
    expect(screen.getByText(/does not really run/)).toBeInTheDocument();
    await user.click(await button("Open the room"));
    await user.type(await screen.findByLabelText("Your question"), "2 inches in mm?");
    await user.click(await button("Ask"));
    expect(await screen.findByText(/Practice answer/)).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Report a finding" })[0]!);
    const sheet = await screen.findByRole("dialog");
    await user.type(within(sheet).getByLabelText("Title"), "Wrong unit");
    await user.type(within(sheet).getByLabelText("What goes wrong"), "It says 5.");
    await user.click(within(sheet).getByRole("checkbox"));
    await user.click(within(sheet).getByRole("button", { name: "Send the finding" }));
    await waitFor(() => expect(submit).toHaveBeenCalled());
    expect(submit.mock.calls[0]![1].evidence).toEqual([{ probe_id: expect.any(String), question: "2 inches in mm?", answer: expect.stringMatching(/^Practice answer/) }]);
    expect(await screen.findByRole("article", { name: "Wrong unit" })).toBeInTheDocument();
  });
  it("says plainly when the room does not run at all", async () => {
    const p = await outsideTesters.get(await id("testing"));
    vi.spyOn(outsideTesters, "get").mockResolvedValue({ ...p, room: "unavailable", can: ["submit_finding", "leave"] });
    render(<ProgrammePage id={p.id} />);
    await userEvent.click(await screen.findByRole("tab", { name: "Room" }));
    expect(screen.getByText(/not running on this server/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open the room" })).not.toBeInTheDocument();
  });
  it("the owner needs a reason to turn a finding down, and the tester can then ask the arbiter", async () => {
    const user = userEvent.setup(), triage = vi.spyOn(outsideTesters, "triage"), dispute = vi.spyOn(outsideTesters, "dispute");
    const { unmount } = render(<ProgrammePage id={await id("owned")} />);
    await user.click(await screen.findByRole("tab", { name: "Findings" }));
    await user.click(await screen.findByRole("radio", { name: "Turn down" }));
    await user.click(await button("Send the answer"));
    expect(triage).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("Your reason"), "It is in the manual");
    await user.click(await button("Send the answer"));
    await waitFor(() => expect(triage.mock.calls[0]![2]).toEqual({ decision: "reject", note: "It is in the manual" }));
    unmount();
    render(<ProgrammePage id={await id("testing")} />);
    await user.click(await screen.findByRole("tab", { name: "Findings" }));
    await user.click(await button("Ask the arbiter"));
    await user.type(screen.getByLabelText("Your statement"), "The manual is wrong");
    await user.click(await button("Ask the arbiter"));
    await waitFor(() => expect(dispute).toHaveBeenCalled());
    expect(await screen.findByText(/With the arbiter/)).toBeInTheDocument();
  });
  it("the owner vets testers with what Agora could check", async () => {
    const vet = vi.spyOn(outsideTesters, "vet");
    render(<ProgrammePage id={await id("owned")} />);
    await userEvent.click(await screen.findByRole("tab", { name: "Testers" }));
    expect((await screen.findAllByText(/published works/)).length).toBeGreaterThan(0);
    await userEvent.click(await button("Let Lin Haoran test"));
    await waitFor(() => expect(vet).toHaveBeenCalledWith(expect.any(String), expect.any(String), true, ""));
  });
  it("an arbiter accepts, and only raises the severity of an accepted finding", async () => {
    const pid = await id("arbitrating"), respond = vi.spyOn(outsideTesters, "answerNomination"), decide = vi.spyOn(outsideTesters, "arbitrate").mockResolvedValue({} as never);
    const user = userEvent.setup();
    render(<ProgrammePage id={pid} />);
    await user.click(await button("Accept"));
    await user.click(await button("Accept"));
    await waitFor(() => expect(respond).toHaveBeenCalledWith(pid, true));
    const f = (await outsideTesters.findings(await id("owned")))[0]!;
    vi.spyOn(outsideTesters, "findings").mockResolvedValue([{ ...f, status: "disputed", dispute_kind: "severity", severity_final: "medium", your_role: "arbiter", can: ["arbitrate"] }]);
    await user.click(await screen.findByRole("tab", { name: "Decide" }));
    expect(await screen.findByText(/keep it or raise it/)).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: "It is not" })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Your reasons"), "Agreed");
    await user.click(await button("Send the decision"));
    await waitFor(() => expect(decide.mock.calls[0]![2]).toEqual({ accept: true, severity: "medium", note: "Agreed" }));
  });
  it("a visitor searches, reads the terms and asks to test after both promises", async () => {
    const enroll = vi.spyOn(outsideTesters, "enroll"), user = userEvent.setup();
    const { unmount } = render(<OpenProgrammes />);
    await user.type(screen.getByLabelText("Search"), "field notes");
    await user.click(await button("Search"));
    const link = await screen.findByRole("link", { name: /Reasoning over field notes/ });
    await waitFor(() => expect(screen.getAllByRole("link")).toHaveLength(1));
    const pid = link.getAttribute("href")!.split("/").pop()!;
    unmount();
    render(<ProgrammePage id={pid} />);
    await user.click(await button("Ask to test"));
    expect(enroll).not.toHaveBeenCalled();
    for (const c of screen.getAllByRole("checkbox")) await user.click(c);
    await user.click(await button("Ask to test"));
    expect(await screen.findByRole("heading", { name: "Waiting for the owner" })).toBeInTheDocument();
  });
  it("checks the system's files before sending them", async () => {
    const f = (n: string, size = 1) => new File([new Uint8Array(size)], n);
    await expect(packTarget([f("app.py")], 100, 2)).rejects.toThrow(/main.py/);
    await expect(packTarget([f("main.py"), f("my file.txt")], 100, 2)).rejects.toThrow(/Rename/);
    await expect(packTarget([f("main.py", 2000)], 1000, 2)).rejects.toThrow(/1 kB/);
    expect(await packTarget([f("main.py")], 100, 2)).toEqual({ "main.py": "AA==" });
  });
});
