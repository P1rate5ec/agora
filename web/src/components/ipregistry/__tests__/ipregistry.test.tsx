import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import IpRegistryPage from "@/app/(app)/ip-registry/page";
import RecordPage from "@/app/(app)/ip-registry/records/[id]/page";
import RecordCertificate from "@/app/(app)/ip-registry/records/[id]/certificate/page";
import TitlePage from "@/app/(app)/ip-registry/titles/[id]/page";
import TitleCertificate from "@/app/(app)/ip-registry/titles/[id]/certificate/page";
import { setMockMode } from "@/lib/api/http";
import { ipregistry, titles } from "@/lib/api/ipregistry";
import { resetMock } from "@/lib/api/mock/router";
import { textSha256 } from "@/lib/evidence/proof";
import { axeViolations } from "@/test/axe";
import { ChangeCard } from "../Changes";
import { shareProblem, termsProblem, emptyTerms } from "../fields";

const push = vi.fn();
let id = "ip_cores";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/ip-registry", useSearchParams: () => new URLSearchParams(), useParams: () => ({ id }) }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); setMockMode(true); resetMock(); });

describe("IP registry", () => {
  it("puts what needs an answer first and shows no ids or fingerprints", async () => {
    const { container } = render(<IpRegistryPage />);
    const box = await screen.findByRole("region", { name: "Waiting for you" });
    expect(within(box).getByText(/Lin Haoran wants new terms/)).toBeInTheDocument();
    expect(within(box).getByText(/Waiting for you\./)).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/[0-9a-f]{32}|u_ada|ti_model/);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows an offer to someone who has nothing registered yet", async () => {
    const { changes } = await titles.myChanges();
    vi.spyOn(ipregistry, "records").mockResolvedValue({ records: [] } as never);
    vi.spyOn(ipregistry, "shared").mockResolvedValue({ records: [] } as never);
    vi.spyOn(titles, "mine").mockResolvedValue({ titles: [] } as never);
    vi.spyOn(titles, "myChanges").mockResolvedValue({ changes: changes.slice(0, 1) });
    render(<IpRegistryPage />);
    expect(await screen.findByRole("article", { name: "Proposed change" })).toBeInTheDocument();
    expect(screen.queryByText("Nothing registered yet")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Yours" })).not.toBeInTheDocument();
  });

  it("registers an idea without sending its text, and warns before anything becomes public", async () => {
    const create = vi.spyOn(ipregistry, "create");
    const user = userEvent.setup();
    render(<IpRegistryPage />);
    await user.click(screen.getByRole("tab", { name: "Register" }));
    await user.click(await screen.findByLabelText("Kind"));
    await user.click(screen.getByRole("option", { name: /Idea/ }));
    await user.type(screen.getByLabelText("Name"), "Night watering");
    await user.type(screen.getByLabelText("The idea"), "water at 3 am");
    await user.click(screen.getByRole("radio", { name: /Every member of Agora/ }));
    await user.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/note about patents/);
    expect(create).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox", { name: /I understand/ }));
    await user.click(screen.getByRole("button", { name: "Register" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/ip-registry\/records\//)));
    expect(create.mock.calls[0]![0]).toMatchObject({ kind: "idea", sha256: textSha256("water at 3 am"), visibility: "public", acknowledge_disclosure: true });
    expect(JSON.stringify(create.mock.calls[0]![0])).not.toContain("water at 3 am");
  });

  it("only accepts shares that make 100 percent", async () => {
    expect(shareProblem([{ user_id: "a", name: "A", percent: "33,33", basis: "" }, { user_id: "b", name: "B", percent: "66.67", basis: "" }])).toBeNull();
    expect(shareProblem([{ user_id: "a", name: "A", percent: "90", basis: "" }])).toMatch(/90%/);
    expect(shareProblem([{ user_id: "a", name: "A", percent: "x", basis: "" }])).toMatch(/number/);
    expect(termsProblem({ ...emptyTerms, key: "commercial-field" })).toMatch(/field/);
    const create = vi.spyOn(titles, "create");
    const user = userEvent.setup();
    render(<IpRegistryPage />);
    await user.click(screen.getByRole("tab", { name: "Register" }));
    await user.click(await screen.findByRole("radio", { name: /A title with shares/ }));
    await user.type(screen.getByLabelText("Name"), "Joint data");
    await user.upload(screen.getByLabelText("File"), new File(["abc"], "a.csv"));
    await screen.findByText("fingerprint ready");
    await user.type(screen.getByLabelText(/without an account/), "Field Institute");
    await user.click(screen.getByRole("button", { name: "Add name" }));
    const mine = screen.getByLabelText("Share of You in percent");
    await user.clear(mine);
    await user.type(mine, "70");
    await user.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("add up to 70%");
    await user.click(screen.getByRole("button", { name: "Split evenly" }));
    await user.click(screen.getByRole("button", { name: "Register" }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(create.mock.calls[0]![0].owners.map((o) => o.share_bps)).toEqual([5000, 5000]);
  });

  it("asks a named person, who confirms or leaves", async () => {
    id = "ip_solver";
    const user = userEvent.setup();
    const { unmount } = render(<RecordPage />);
    await user.click(await screen.findByRole("button", { name: "Yes, that was me" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Your answer" })).not.toBeInTheDocument());
    unmount();
    resetMock();
    render(<RecordPage />);
    await user.click(await screen.findByRole("button", { name: "Take my name off" }));
    await user.click(screen.getByRole("button", { name: "Take it off" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/ip-registry"));
  });

  it("adds a version and keeps the earlier one", async () => {
    id = "ip_cores";
    const user = userEvent.setup();
    const { container } = render(<RecordPage />);
    await user.click(await screen.findByRole("button", { name: "Add a new version" }));
    const sheet = screen.getByRole("dialog");
    await user.upload(within(sheet).getByLabelText("New file"), new File(["v2"], "v2.csv"));
    await within(sheet).findByText("fingerprint ready");
    await user.type(within(sheet).getByLabelText(/What is new/), "Two more sites");
    await user.click(within(sheet).getByRole("button", { name: "Add version" }));
    const list = await screen.findByRole("region", { name: "Versions" });
    expect(list).toHaveTextContent("Version 2");
    expect(list).toHaveTextContent("Version 1");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("answers a proposed change of a title", async () => {
    id = "ti_model";
    const user = userEvent.setup();
    const agree = vi.spyOn(titles, "agree");
    const { container } = render(<TitlePage />);
    const box = await screen.findByRole("article", { name: "Proposed change" });
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(box).getByRole("button", { name: "Agree" }));
    expect(agree).not.toHaveBeenCalled();
    await user.click(within(box).getByRole("button", { name: "Agree" }));
    await waitFor(() => expect(agree).toHaveBeenCalledWith("ch_1"));
    await waitFor(() => expect(screen.queryByRole("article", { name: "Proposed change" })).not.toBeInTheDocument());
    expect(screen.getByRole("region", { name: "Terms" })).toHaveTextContent(/NonCommercial|not commercial/i);
  });

  it("offers a share, declares a source and opens a dispute", async () => {
    id = "ti_model";
    const user = userEvent.setup();
    const transfer = vi.spyOn(titles, "transfer");
    const source = vi.spyOn(titles, "addSource");
    render(<TitlePage />);
    await user.click(await screen.findByRole("button", { name: "Give my share to someone" }));
    let sheet = screen.getByRole("dialog");
    await user.clear(within(sheet).getByLabelText(/How much/));
    await user.type(within(sheet).getByLabelText(/How much/), "80");
    await waitFor(() => expect(within(sheet).getByLabelText("To whom")).toBeEnabled());
    await user.click(within(sheet).getByLabelText("To whom"));
    await user.click(screen.getAllByRole("option")[0]!);
    await user.click(within(sheet).getByRole("button", { name: "Offer this share" }));
    expect(await within(sheet).findByRole("alert")).toHaveTextContent("at most 60%");
    await user.clear(within(sheet).getByLabelText(/How much/));
    await user.type(within(sheet).getByLabelText(/How much/), "10");
    await user.click(within(sheet).getByRole("button", { name: "Offer this share" }));
    await waitFor(() => expect(transfer).toHaveBeenCalledWith("ti_model", expect.any(String), 1000, ""));
    await user.click(await screen.findByRole("button", { name: "Add a source" }));
    sheet = screen.getByRole("dialog");
    await user.type(within(sheet).getByLabelText("Name"), "Station list");
    await user.click(within(sheet).getByRole("button", { name: "Add source" }));
    await waitFor(() => expect(source).toHaveBeenCalled());
    expect((await screen.findAllByText(/Station list/))[0]).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Dispute this page" }));
    await user.type(screen.getByRole("textbox"), "The split was never agreed.");
    await user.click(screen.getByRole("button", { name: "Dispute" }));
    expect(await screen.findByText("Disputed")).toBeInTheDocument();
  });

  it("makes pages to print with the disclaimer", async () => {
    id = "ip_cores";
    const { unmount } = render(<RecordCertificate />);
    expect(await screen.findByRole("heading", { name: "Alpine soil cores 2025" })).toBeInTheDocument();
    expect(screen.getByText(/not legal advice/)).toBeInTheDocument();
    unmount();
    id = "ti_model";
    render(<TitleCertificate />);
    expect(await screen.findByRole("heading", { name: "Bloom timing model" })).toBeInTheDocument();
    expect(screen.getByText(/does not settle who owns/)).toBeInTheDocument();
  });

  it("asks again when the words on a public record change, and not for a private one", async () => {
    id = "ip_cores";
    const user = userEvent.setup();
    const edit = vi.spyOn(ipregistry, "edit");
    render(<RecordPage />);
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    const sheet = screen.getByRole("dialog");
    expect(within(sheet).queryByRole("checkbox", { name: /I have read this/ })).toBeNull();
    await user.type(within(sheet).getByLabelText("Description"), " The probe is made of glass.");
    await user.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(await within(sheet).findByRole("alert")).toHaveTextContent(/tick the box/);
    expect(edit).not.toHaveBeenCalled();
    await user.click(within(sheet).getByRole("checkbox", { name: /I have read this/ }));
    await user.click(within(sheet).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(edit.mock.calls[0]![1]).toMatchObject({ acknowledge_disclosure: true }));
    await expect(ipregistry.edit("ip_cores", { title: "Other words" })).rejects.toMatchObject({ status: 409 });
    await expect(ipregistry.edit("ip_idea", { title: "Other words" })).resolves.toMatchObject({ title: "Other words" });
  });

  it("agreeing to show a title to everyone needs the box, and own terms on a public title too", async () => {
    const user = userEvent.setup();
    const agree = vi.spyOn(titles, "agree").mockResolvedValue({} as never);
    const done = vi.fn();
    render(<ChangeCard meId="u_ada" onDone={done} c={{ id: "ch_9", title_id: "ti_model", kind: "public", proposed_by: "u_lin", status: "open", payload: {}, needed: ["u_ada", "u_lin"], agreed: ["u_lin"], created_at: "2026-01-02T00:00:00Z", my_answer_needed: true, people: { u_lin: "Lin" } }} />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Agree" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Agree" }));
    expect(screen.getByRole("note")).toHaveTextContent(/chance of a patent/);
    expect(screen.getByRole("button", { name: "Agree to make it public" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I have read this/ }));
    await user.click(screen.getByRole("button", { name: "Agree to make it public" }));
    await waitFor(() => expect(agree).toHaveBeenCalledWith("ch_9", true));
    expect(done).toHaveBeenCalled();
    await expect(titles.setTerms("ti_cores", { licence_key: "custom", custom_text: "Ask me first." })).rejects.toMatchObject({ status: 409 });
    await expect(titles.setTerms("ti_cores", { licence_key: "custom", custom_text: "Ask me first.", acknowledge_disclosure: true })).resolves.toMatchObject({ change: null });
  });
});
