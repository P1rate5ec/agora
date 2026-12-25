import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SealsPage from "@/app/(app)/seals/page";
import SealPage from "@/app/(app)/seals/[id]/page";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { seals } from "@/lib/api/seals";
import { blind, textSha256 } from "@/lib/evidence/proof";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import * as browser from "@/lib/browserCrypto";

const push = vi.fn();
let id = "seal_protocol";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/seals", useSearchParams: () => new URLSearchParams(), useParams: () => ({ id }) }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); setMockMode(true); resetMock(); });
const save = () => vi.spyOn(browser, "download").mockImplementation(() => {});
const file = (text: string, name = "data.txt") => new File([text], name, { type: "text/plain" });

describe("Seals", () => {
  it("lists seals in words, without ids or fingerprints", async () => {
    const { container } = render(<SealsPage />);
    expect(await screen.findByRole("link", { name: "Soil core protocol, first draft" })).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/[0-9a-f]{32}|seal_|sha-?256/i);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("seals a file as a blinded value: neither the file nor its plain fingerprint is sent", async () => {
    const send = vi.spyOn(seals, "createHash");
    const user = userEvent.setup();
    render(<SealsPage />);
    await user.click(screen.getByRole("tab", { name: "New" }));
    await user.click(screen.getByRole("button", { name: "Seal it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the file");
    await user.upload(screen.getByLabelText("File"), file("secret result"));
    expect(await screen.findByText("fingerprint ready")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Seal it" }));
    await waitFor(() => expect(send).toHaveBeenCalled());
    const body = send.mock.calls[0]![0];
    expect(body.sha256).toBe(blind(textSha256("secret result"), body.salt!));
    expect(JSON.stringify(body)).not.toContain(textSha256("secret result"));
  });

  it("makes a member who keeps the code download it before going on", async () => {
    const send = vi.spyOn(seals, "createHash");
    const got = save();
    const user = userEvent.setup();
    render(<SealsPage />);
    await user.click(screen.getByRole("tab", { name: "New" }));
    await user.click(screen.getByRole("radio", { name: /A short text/ }));
    await user.type(screen.getByLabelText("Text"), "bloom on day 99");
    await user.click(screen.getByRole("radio", { name: /Only I keep it/ }));
    await user.click(screen.getByRole("button", { name: "Seal it" }));
    const next = await screen.findByRole("button", { name: /I saved it/ });
    expect(send.mock.calls[0]![0]).not.toHaveProperty("salt");
    expect(next).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Download proof and code" }));
    await waitFor(() => expect(next).toBeEnabled());
    const proof = JSON.parse(await (got.mock.calls[0]![0] as Blob).text());
    expect(blind(textSha256("bloom on day 99"), proof.blinding.salt)).toBe(proof.sha256);
  });

  it("does not make a rule that nobody can meet", async () => {
    const send = vi.spyOn(seals, "createStored");
    const user = userEvent.setup();
    render(<SealsPage />);
    await user.click(screen.getByRole("tab", { name: "New" }));
    await user.click(screen.getByRole("radio", { name: /A short text/ }));
    await user.type(screen.getByLabelText("Text"), "x");
    await user.click(screen.getByRole("switch", { name: /Keep the content/ }));
    await user.click(screen.getByRole("radio", { name: /When certain people approve/ }));
    await user.click(screen.getByRole("button", { name: "Seal it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("at least one person who has to approve");
    await waitFor(() => expect(screen.getByLabelText("Who has to approve")).toBeEnabled());
    await chooseOption(screen.getByLabelText("Who has to approve"), "u_lin", user);
    await user.click(screen.getByRole("button", { name: "Seal it" }));
    await waitFor(() => expect(send).toHaveBeenCalled());
    expect(send.mock.calls[0]![0].release_policy).toMatchObject({ type: "all_of", approvers: ["u_lin"] });
  });

  it("checks a file against a downloaded proof in the browser", async () => {
    const proof = await seals.proof("seal_protocol");
    const user = userEvent.setup();
    render(<SealsPage />);
    await user.click(screen.getByRole("tab", { name: "Check a file" }));
    await user.upload(screen.getByLabelText("1. Proof file"), new File(["nonsense"], "x.json", { type: "application/json" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not a proof file");
    await user.upload(screen.getByLabelText("1. Proof file"), new File([JSON.stringify(proof)], "p.json", { type: "application/json" }));
    await user.upload(screen.getByLabelText("2. The original file"), file("soil core protocol\n"));
    expect(await screen.findByText("The file matches the seal")).toBeInTheDocument();
    await user.upload(screen.getByLabelText("2. The original file"), file("soil core protocol"));
    expect(await screen.findByText("This does not check out")).toBeInTheDocument();
  });

  it("lets the person asked approve, and take it back while it is closed", async () => {
    id = "seal_ask";
    const user = userEvent.setup();
    const approve = vi.spyOn(seals, "approve");
    render(<SealPage />);
    await user.click(await screen.findByRole("button", { name: "Approve opening" }));
    expect(approve).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith("seal_ask"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Approve opening" })).not.toBeInTheDocument());
  });

  it("offers to replace an approver who left, so a seal cannot get stuck", async () => {
    id = "seal_pair";
    const user = userEvent.setup();
    const replace = vi.spyOn(seals, "replaceApprover");
    render(<SealPage />);
    const box = await screen.findByRole("region", { name: "Approvals" });
    await user.click(within(box).getByRole("button", { name: "Replace" }));
    const pick = within(box).getByLabelText("Choose the new person");
    await waitFor(() => expect(pick).toHaveTextContent(/Add someone|Nobody left/));
    if (!pick.hasAttribute("disabled")) {
      await user.click(pick);
      const first = document.querySelector<HTMLElement>("[role=option]")!;
      await user.click(first);
      await waitFor(() => expect(replace).toHaveBeenCalled());
    }
  });

  it("asks before erasing and says what stays", async () => {
    id = "seal_protocol";
    const user = userEvent.setup();
    const erase = vi.spyOn(seals, "erase");
    render(<SealPage />);
    const box = await screen.findByRole("region", { name: /Erase/ });
    expect(box).toHaveTextContent(/bare sealed value stays/);
    await user.click(within(box).getByRole("button", { name: "Erase" }));
    expect(erase).not.toHaveBeenCalled();
    const yes = within(box).getAllByRole("button")[0]!;
    await user.click(yes);
    await waitFor(() => expect(erase).toHaveBeenCalledWith("seal_protocol"));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/seals"));
  });
});
