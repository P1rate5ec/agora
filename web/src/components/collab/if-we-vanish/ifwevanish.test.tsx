import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { clearToasts } from "@/components/kit";
import { vault } from "@/lib/api";
import { ifwevanish, type DepositBody } from "@/lib/api/ifwevanish";
import { mockPerson } from "@/lib/api/mock/ifwevanish";
import { resetMock } from "@/lib/api/mock/router";
import { vaultMock } from "@/lib/api/mock/vault";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { download } from "@/lib/browserCrypto";
import { safetyCode } from "@/lib/crypto/recovery";
import { exportIdentity, generateIdentity, saveWrappedIdentity } from "@/lib/vault/crypto";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { IfWeVanishScreen } from "./Screen";
import { bytesOf, KEEP_MAX, openFile, openOwnKey, passOn, rebuildKey, sealFile, splitKey } from "./sealing";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/if-we-vanish", useSearchParams: () => new URLSearchParams() }));
vi.mock("@/lib/browserCrypto", async (real) => ({ ...(await real<typeof import("@/lib/browserCrypto")>()), download: vi.fn() }));
const PASS = "correct horse battery";

beforeEach(() => {
  setMockMode(true);
  resetMock();
  setSession(devSession("u_ada"));
});
afterEach(() => { vi.restoreAllMocks(); vi.mocked(download).mockClear(); push.mockClear(); clearToasts(); });

const show = (id: string | null = null) => render(<AuthProvider><IfWeVanishScreen depositId={id} /></AuthProvider>);
async function myVaultKey() {
  const me = await generateIdentity();
  await saveWrappedIdentity("u_ada", await exportIdentity(me, PASS, 1000));
  vaultMock("PUT", "/vault/keys/me", { public_key: me.publicKeyB64 }, "u_ada");
  return me;
}
async function unlock(user: ReturnType<typeof userEvent.setup>) {
  const form = await screen.findByRole("form", { name: "Unlock vault" });
  await user.type(within(form).getByLabelText("Passphrase"), PASS);
  await user.click(screen.getByRole("button", { name: "Unlock" }));
}

describe("the key never needs Agora", () => {
  it("k pieces passed on by agents rebuild the key and open the file; fewer do not", async () => {
    const [a, b, c, to, owner] = await Promise.all(Array.from({ length: 5 }, () => generateIdentity()));
    const sealed = await sealFile(new File(["weights"], "weights.bin", { type: "application/x-w" }));
    const agents = [a, b, c].map((p, i) => ({ user_id: `a${i}`, public_key: p!.publicKeyB64 }));
    const p = await splitKey(sealed.keyB64, agents, 2, owner!.publicKeyB64);
    expect(JSON.stringify(p)).not.toContain(sealed.keyB64);
    const target = { user_id: "r", public_key: to!.publicKeyB64 };
    const one = await passOn(p.shares![0]!.envelope, a!, p.share_ref!, target);
    const three = await passOn(p.shares![2]!.envelope, c!, p.share_ref!, target);
    const copy = await bytesOf(sealed.blob);
    const file = await openFile(copy, await rebuildKey([one.envelope, three.envelope], to!, p.share_ref!), sealed.sha256);
    expect([file.name, new TextDecoder().decode(await bytesOf(file))]).toEqual(["weights.bin", "weights"]);
    await expect(rebuildKey([one.envelope], to!, p.share_ref!)).rejects.toThrow(/pieces/);
    await expect(passOn(p.shares![0]!.envelope, b!, p.share_ref!, target)).rejects.toThrow(/earlier key/);
    await expect(passOn(p.shares![0]!.envelope, a!, "iwv-another-deposit", target)).rejects.toThrow(/another deposit/);
    expect(await openOwnKey(p.owner_envelope!, owner!)).toBe(sealed.keyB64);
  });
  it("refuses a copy that is not the deposited one", async () => {
    const s = await sealFile(new File(["x"], "x"));
    await expect(openFile(new Uint8Array(40), new Uint8Array(32), s.sha256)).rejects.toThrow(/not the deposited copy/);
  });
});

describe("list", () => {
  it("puts what needs me first and passes axe", async () => {
    const { container } = show();
    const mine = await screen.findByRole("region", { name: "Needs you" });
    expect(within(mine).getByText("Coral imaging pipeline")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Other deposits" })).getByText(/Next check-in due/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });
  it("explains itself when empty, and offers a retry on an error", async () => {
    const list = vi.spyOn(ifwevanish, "list").mockRejectedValueOnce(new ApiError(500, "Server is resting"));
    const user = userEvent.setup();
    show();
    expect(await screen.findByText(/Server is resting/)).toBeInTheDocument();
    list.mockResolvedValue({ items: [], next_offset: null });
    await user.click(screen.getByRole("button", { name: /Try again/ }));
    await user.click(await screen.findByRole("button", { name: "Make a deposit" }));
    expect(screen.getByRole("form", { name: "New deposit" })).toBeInTheDocument();
  });
});

describe("set-up", () => {
  async function toAgents(user: ReturnType<typeof userEvent.setup>) {
    show();
    await user.click(await screen.findByRole("button", { name: "New deposit" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Give the deposit a title.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Title"), "Model weights");
    await waitFor(() => expect(screen.getByLabelText("Whose deposit is it?")).toBeInTheDocument());
    await chooseOption(screen.getByLabelText("Whose deposit is it?"), "g_bayes");
    await user.upload(screen.getByLabelText("File"), new File(["the weights"], "w.bin"));
    await screen.findByText(/Encrypted on this device: w.bin/);
    await user.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByLabelText("Person");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText(/at least one person who would receive/)).toBeInTheDocument();
    await chooseOption(screen.getByLabelText("Person"), "u_kwame");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Release agents", { selector: "legend" });
  }
  it("walks through four steps and sends pieces, never the key", async () => {
    await myVaultKey();
    const create = vi.spyOn(ifwevanish, "create");
    const user = userEvent.setup();
    await toAgents(user);
    await user.click(screen.getByRole("checkbox", { name: "Tomas Berg" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Choose at least two release agents.")).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Mira Solheim" }));
    await user.click(screen.getByRole("checkbox", { name: "Kwame Mensah" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    const beat = await screen.findByLabelText("Check in every (days)");
    await user.clear(beat);
    await user.type(beat, "3");
    await user.click(screen.getByRole("button", { name: "Make the deposit" }));
    expect(await screen.findByText(/must be 7 to 365 days/)).toBeInTheDocument();
    await user.clear(beat);
    await user.type(beat, "60");
    expect(screen.getByText(/at the earliest that day/)).toBeInTheDocument();
    expect(await axeViolations(screen.getByRole("form", { name: "New deposit" }))).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Make the deposit" }));
    await waitFor(() => expect(push).toHaveBeenCalled());
    const sent = create.mock.calls[0]![0] as DepositBody;
    expect(sent.key_b64).toBeUndefined();
    expect(sent).toMatchObject({ title: "Model weights", group_id: "g_bayes", heartbeat_days: 60, challenge_days: 14, k: 2, beneficiaries: [{ user_id: "u_kwame" }] });
    expect(sent.shares).toHaveLength(3);
    expect(sent.owner_envelope).toBeTruthy();
    expect(JSON.stringify(sent)).not.toContain("w.bin");
  });
  it("says who has no vault key, and lets Agora hold the key as an honest second choice", async () => {
    const create = vi.spyOn(ifwevanish, "create");
    const user = userEvent.setup();
    await toAgents(user);
    await user.click(screen.getByRole("checkbox", { name: "Noor Haddad" }));
    await user.click(screen.getByRole("checkbox", { name: "Mira Solheim" }));
    expect(await screen.findByText(/Noor Haddad has no vault key yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(await screen.findByRole("button", { name: "Make the deposit" }));
    expect(await screen.findByText(/Not every release agent has set up a vault key/)).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Back" }));
    await user.click(await screen.findByRole("radio", { name: /Agora holds the key/ }));
    expect(screen.getByText(/could technically open the deposit/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(await screen.findByRole("button", { name: "Make the deposit" }));
    await waitFor(() => expect(create.mock.calls[0]![0].key_b64).toBeTruthy());
  });
  it("a file too large for Agora has to be stored by the depositor first", async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("button", { name: "New deposit" }));
    await user.type(screen.getByLabelText("Title"), "Big");
    await user.upload(screen.getByLabelText("File"), new File([new Uint8Array(KEEP_MAX + 1)], "big.bin"));
    await user.click(await screen.findByRole("button", { name: "Download the encrypted copy" }));
    expect(download).toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText(/Give the web address/)).toBeInTheDocument();
  });
});

describe("one deposit", () => {
  it("shows the next date and checks in with one tap", async () => {
    const user = userEvent.setup();
    const { container } = show("iwv_ours");
    const status = await screen.findByRole("region", { name: "Status" });
    expect(within(status).getByText("(in 9 days)")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(status).getByRole("button", { name: "We are still here" }));
    expect(await screen.findByText("(in 30 days)")).toBeInTheDocument();
  });
  it("a failed check-in is shown, not swallowed", async () => {
    vi.spyOn(ifwevanish, "checkIn").mockRejectedValueOnce(new ApiError(503, "Try again in a minute"));
    const user = userEvent.setup();
    show("iwv_late");
    expect(await screen.findByText(/stops the release process at once/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "We are still here" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again in a minute");
    await user.click(screen.getByRole("button", { name: "We are still here" }));
    expect(await screen.findByText("Closed and watched")).toBeInTheDocument();
  });
  it("cancelling asks first and can be stopped; settings and recipients can change", async () => {
    const user = userEvent.setup();
    show("iwv_ours");
    await user.click(await screen.findByRole("button", { name: "Cancel deposit" }));
    await user.click(screen.getByRole("button", { name: "Cancel this deposit" }));
    await user.click(screen.getByRole("button", { name: "Yes, cancel it" }));
    await user.click(await screen.findByRole("button", { name: "Keep the deposit" }));
    await waitFor(() => expect(screen.queryByText(/will be cancelled and its key/)).not.toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Recipients" }));
    await user.click(await screen.findByRole("button", { name: "Remove Noor Haddad" }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("Nobody yet.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Title and timing" }));
    const beat = await screen.findByLabelText("Check in every (days)");
    await user.clear(beat);
    await user.type(beat, "90");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/\(in 69 days\)/)).toBeInTheDocument();
  });
  it("an agent passes the piece on only when the code matches", async () => {
    await myVaultKey();
    const approve = vi.spyOn(ifwevanish, "approve");
    const user = userEvent.setup();
    const { container } = show("iwv_agent");
    await unlock(user);
    const code = await screen.findByLabelText(/Code from Sofía Ramírez/);
    await user.type(code, "0000 0000");
    await user.click(screen.getByRole("button", { name: /Agree and pass/ }));
    expect(await screen.findByText(/does not match/)).toBeInTheDocument();
    await user.type(code, "{Backspace}");
    expect(screen.queryByText(/does not match/)).not.toBeInTheDocument();  // not beside a code that was corrected
    expect(approve).not.toHaveBeenCalled();
    expect(await axeViolations(container)).toEqual([]);
    await user.clear(code);
    await user.type(code, await safetyCode((await mockPerson("u_sofia")).publicKeyB64));
    await user.click(screen.getByRole("button", { name: /Agree and pass/ }));
    expect(await screen.findByText(/You agreed to the release/)).toBeInTheDocument();
    expect(approve.mock.calls[0]![1]).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Take back my approval" }));
    await user.click(screen.getByRole("button", { name: "Take back" }));
    expect(await screen.findByText(/approval was taken back|To agree|Code from/)).toBeInTheDocument();
  });
  it("a recipient sees their own code and opens the deposit", async () => {
    const me = await myVaultKey();
    const user = userEvent.setup();
    const { container } = show("iwv_mine");
    expect(await screen.findByText(await safetyCode(me.publicKeyB64))).toBeInTheDocument();
    await unlock(user);
    await user.click(await screen.findByRole("button", { name: "Open and download" }));
    expect(await screen.findByText(/Opened and checked: handover.txt/)).toBeInTheDocument();
    expect(screen.getByLabelText("Deposited instructions")).toHaveTextContent("make reproduce");
    expect(vi.mocked(download).mock.calls[0]![1]).toBe("handover.txt");
    expect(await axeViolations(container)).toEqual([]);
  });
  it("does not say that a member has no vault key when the check failed", async () => {
    const me = await myVaultKey();
    vi.spyOn(vault, "getKey").mockRejectedValueOnce(new ApiError(429, "too many requests"));
    const user = userEvent.setup();
    show("iwv_mine");
    expect(await screen.findByText(/Could not check your vault key/)).toBeInTheDocument();
    expect(screen.queryByText(/no vault key yet/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(await safetyCode(me.publicKeyB64))).toBeInTheDocument();
  });
  it("a late agent is not asked to agree to what is already released", async () => {
    await myVaultKey();
    const d = await ifwevanish.get("iwv_agent");
    vi.spyOn(ifwevanish, "get").mockResolvedValue({ ...d, state: "released", released_at: new Date().toISOString() });
    vi.spyOn(ifwevanish, "myShare").mockResolvedValue({ envelope: {} as never, share_ref: "x", key_changed: false,
      recipients: [{ user_id: "u_sofia", public_key: null, fingerprint: null, handed_over: false, enough: true }] });
    show("iwv_agent");
    expect(await screen.findByText(/Nothing is left for you to do/)).toBeInTheDocument();
    expect(screen.queryByText(/To agree/)).not.toBeInTheDocument();
  });
  it("speaks to one person as one person", async () => {
    const d = await ifwevanish.get("iwv_late");
    vi.spyOn(ifwevanish, "get").mockResolvedValue({ ...d, group_id: null, your_roles: ["company"], trigger: { ...d.trigger, evidence: "no check-in for 30 days" } });
    show("iwv_late");
    expect(await screen.findByText("You did not check in for 30 days.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "I am still here" })).toBeInTheDocument();
    expect(screen.queryByText("no check-in for 30 days")).not.toBeInTheDocument();
  });
  it("warns when the key in this browser is not the registered one", async () => {
    await myVaultKey();
    const other = await generateIdentity();
    await saveWrappedIdentity("u_ada", await exportIdentity(other, PASS, 1000));
    show("iwv_mine");
    expect(await screen.findByText(/not the one registered/)).toBeInTheDocument();
    expect(screen.queryByText(await safetyCode(other.publicKeyB64))).not.toBeInTheDocument();
  });
});
