import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axeViolations } from "@/test/axe";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { vaultMock } from "@/lib/api/mock/vault";
import { vault } from "@/lib/api/vault";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { closeKeystore } from "@/lib/keystore/keystore";
import * as crypto from "@/lib/vault/crypto";
import VaultPage from "@/app/(app)/vault/page";

let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/vault", useSearchParams: () => new URLSearchParams(query) }));
const PASS = "long passphrase";
const saved: { name: string; blob: Blob }[] = [];

beforeEach(async () => {
  setMockMode(true);
  resetMock();
  query = "";
  saved.length = 0;
  setSession(devSession("u_ada"));
  await crypto.forgetWrappedIdentity("u_ada");
  const real = crypto.exportIdentity;
  vi.spyOn(crypto, "exportIdentity").mockImplementation((id, p) => real(id, p, 1000));
  const blobs = new Map<string, Blob>();
  let n = 0;
  Object.assign(URL, { createObjectURL: (b: Blob) => { blobs.set(`blob:${++n}`, b); return `blob:${n}`; }, revokeObjectURL: () => undefined });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push({ name: this.download, blob: blobs.get(this.href)! }); });
});
afterEach(async () => { vi.restoreAllMocks(); await closeKeystore(); });

const page = () => render(<AuthProvider><VaultPage /></AuthProvider>);
async function setUp(user: ReturnType<typeof userEvent.setup>, button = "Set up my vault") {
  await user.type(await screen.findByLabelText(/Passphrase \(12\+/), PASS);
  await user.type(screen.getByLabelText("Repeat passphrase"), PASS);
  await user.click(screen.getByRole("button", { name: button }));
  expect(await screen.findByText(/vault key is unlocked/, {}, { timeout: 15_000 })).toBeInTheDocument();
}
async function addNote(user: ReturnType<typeof userEvent.setup>, title: string, text: string) {
  await user.type(screen.getByLabelText(/^Title/), title);
  await user.type(screen.getByLabelText("Note", { selector: "textarea" }), text);
  await user.click(screen.getByRole("button", { name: "Encrypt and save" }));
  expect(await screen.findByRole("button", { name: `Open: ${title}` })).toBeInTheDocument();
}
/** Lin has a vault too (their key pair stays in the test). */
async function linsKey() {
  const lin = await crypto.generateIdentity();
  vaultMock("PUT", "/vault/keys/me", { public_key: lin.publicKeyB64 }, "u_lin");
  return lin;
}

describe("Idea Vault", () => {
  it("sets up a key, saves an encrypted note, opens it and has no accessibility errors", async () => {
    const user = userEvent.setup();
    const { container } = page();
    expect(screen.getByText(/not a patent/)).toBeInTheDocument();
    expect(screen.getByText(/Encrypted on your device; not independently reviewed yet/)).toBeInTheDocument();
    await setUp(user);
    expect(await screen.findByText(/There is no way back in yet/)).toBeInTheDocument(); // nudge until a recovery key exists
    const sent = vi.spyOn(vault, "create");
    await addNote(user, "Fungi idea", "nitrogen routing");
    expect(JSON.stringify(sent.mock.calls)).not.toMatch(/Fungi|nitrogen/);
    expect(screen.getByText(/^Stamped /)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open: Fungi idea" }));
    expect(await screen.findByText("nitrogen routing")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Proof: Fungi idea" }));
    expect(screen.getByText(/It does not show who had the idea first/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  }, 40_000);

  it("shares with a connection, shows who opened it, and stops", async () => {
    const lin = await linsKey();
    const user = userEvent.setup();
    page();
    await setUp(user);
    await addNote(user, "Plan", "the plan");
    await user.click(screen.getByRole("button", { name: "Share: Plan" }));
    expect(await screen.findByText(/You have not checked Lin Haoran's key/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Share with Lin Haoran" }));
    expect(await screen.findByText(/Lin Haoran can open it until/)).toBeInTheDocument();

    const [s] = vaultMock("GET", "/vault/shared-with-me", undefined, "u_lin").out as { id: string }[];
    const got = vaultMock("GET", `/vault/shares/${s!.id}/content`, undefined, "u_lin").out as { ciphertext: string; nonce: string; wrapped_key: crypto.Envelope };
    expect(await crypto.decryptEntry(got.ciphertext, got.nonce, await crypto.unwrapKey(got.wrapped_key, lin))).toBe("the plan");

    await user.click(screen.getByRole("button", { name: "History: Plan" }));
    expect(await screen.findByText(/Lin Haoran opened it/)).toBeInTheDocument();
    expect(screen.getByText(/cannot see whether they read it/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Share: Plan" }));
    expect(await screen.findByText(/opened once/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stop sharing" }));
    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(await screen.findByText("Stopped", { exact: true })).toBeInTheDocument();
  }, 40_000);

  it("will not share with a key that changed until the member says they compared it", async () => {
    await linsKey();
    const cur = vaultMock("GET", "/vault/keys/u_lin", undefined, "u_ada").out as { fingerprint: string };
    vaultMock("PUT", "/vault/keys/me", { public_key: (await crypto.generateIdentity()).publicKeyB64, expected_fingerprint: cur.fingerprint }, "u_lin");
    const user = userEvent.setup();
    page();
    await setUp(user);
    await addNote(user, "Plan", "x");
    await user.click(screen.getByRole("button", { name: "Share: Plan" }));
    expect(await screen.findByText(/changed their vault key/)).toBeInTheDocument();
    const btn = screen.getByRole("button", { name: "Share with Lin Haoran" });
    expect(btn).toBeDisabled();
    await user.click(screen.getByLabelText(/I compared the safety number/));
    expect(btn).toBeEnabled();
  }, 40_000);

  it("opens what was shared with me, marked with my name, from the notification's link", async () => {
    const lin = await linsKey();
    query = "tab=shared";
    const user = userEvent.setup();
    page();
    await setUp(user);
    const mine = vaultMock("GET", "/vault/keys/u_ada", undefined, "u_ada").out as { public_key: string };
    const { body, key } = await crypto.encryptEntry("for your eyes", lin.publicKeyB64, { title: "Draft" });
    const e = vaultMock("POST", "/vault/entries", body, "u_lin").out as { id: string };
    vaultMock("POST", `/vault/entries/${e.id}/shares`, { recipient_id: "u_ada", wrapped_key: await crypto.wrapKey(key, mine.public_key) }, "u_lin");
    await user.click(screen.getByRole("tab", { name: "My entries" }));
    await user.click(screen.getByRole("tab", { name: "Shared with me" }));
    await user.click(await screen.findByRole("button", { name: "Open what Lin Haoran shared" }));
    expect(await screen.findByText("for your eyes")).toBeInTheDocument();
    expect(screen.getByTestId("watermark")).toHaveTextContent(/View-only for Ada Okafor.*cannot prevent it/);
    expect(screen.queryByRole("button", { name: "Save a copy" })).toBeNull();
  }, 40_000);

  it("stores a file encrypted with its name, and gives back a complete proof", async () => {
    const user = userEvent.setup();
    page();
    await setUp(user);
    const sent = vi.spyOn(vault, "create");
    await user.click(screen.getByRole("radio", { name: "File" }));
    const bytes = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0, 255, 1]);
    await user.upload(screen.getByLabelText("File", { selector: "input" }), new File([bytes], "secret-results.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "Encrypt and save" }));
    await user.click(await screen.findByRole("button", { name: "Open: secret-results.pdf" }));
    expect(JSON.stringify(sent.mock.calls)).not.toContain("secret-results");
    expect(await screen.findByText(/cannot be shown here/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save a copy" }));
    expect(saved[0]!.name).toBe("secret-results.pdf");
    expect(saved[0]!.blob.type).toBe("application/octet-stream");
    expect(new Uint8Array(await saved[0]!.blob.arrayBuffer())).toEqual(bytes);
    await user.click(screen.getByRole("button", { name: "Proof: secret-results.pdf" }));
    await user.click(screen.getByRole("button", { name: "Download proof file" }));
    await vi.waitFor(() => expect(saved).toHaveLength(2));
    await user.click(screen.getByText("Check a proof file"));
    await user.upload(screen.getByLabelText("Proof file"), new File([saved[1]!.blob], "p.json"));
    await user.upload(screen.getByLabelText("Original content"), new File([bytes, "x"], "changed.pdf"));
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText(/^No match/)).toBeInTheDocument();
    const proof = JSON.parse(await saved[1]!.blob.text()) as { value: { sha256: string; salt: string } };
    expect(await crypto.verifyCommitment(proof.value.sha256, bytes, crypto.b64d(proof.value.salt))).toBe(true);
  }, 40_000);

  it("refuses a file that is too large before sending anything", async () => {
    vi.spyOn(vault, "limits").mockResolvedValue({ max_content_bytes: 10, max_share_days: 90 });
    const sent = vi.spyOn(vault, "create");
    const user = userEvent.setup();
    page();
    await setUp(user);
    await user.type(screen.getByLabelText("Note", { selector: "textarea" }), "more than ten bytes");
    await user.click(screen.getByRole("button", { name: "Encrypt and save" }));
    expect(await screen.findByText(/the vault takes up to 10 bytes/)).toBeInTheDocument();
    expect(sent).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Note", { selector: "textarea" })).toHaveValue("more than ten bytes");
  }, 40_000);

  it("keeps the earlier key when a new one replaces it, and moves entries over with it", async () => {
    // an entry made with a key this browser has, then a new key
    const old = await crypto.generateIdentity();
    await crypto.saveWrappedIdentity("u_ada", await crypto.exportIdentity(old, "the old passphrase"));
    vaultMock("PUT", "/vault/keys/me", { public_key: old.publicKeyB64 }, "u_ada");
    const { body } = await crypto.encryptEntry("old thoughts", old.publicKeyB64, { title: "Old" });
    vaultMock("POST", "/vault/entries", body, "u_ada");
    const fresh = await crypto.generateIdentity();
    await crypto.saveWrappedIdentity("u_ada", await crypto.exportIdentity(fresh, PASS));
    const { fingerprint } = await import("@/lib/vault/fingerprint");
    vaultMock("PUT", "/vault/keys/me", { public_key: fresh.publicKeyB64, expected_fingerprint: fingerprint(old.publicKeyB64) }, "u_ada");

    const user = userEvent.setup();
    page();
    await user.type(await screen.findByLabelText("Passphrase"), PASS);
    await user.click(screen.getByRole("button", { name: "Unlock" }));
    const form = await screen.findByRole("form", { name: /earlier key/ });
    await user.type(within(form).getByLabelText("Earlier passphrase"), "not it");
    await user.click(within(form).getByRole("button"));
    expect(await within(form).findByRole("alert")).toHaveTextContent(/Wrong passphrase/);
    await user.clear(within(form).getByLabelText("Earlier passphrase"));
    await user.type(within(form).getByLabelText("Earlier passphrase"), "the old passphrase");
    await user.click(within(form).getByRole("button"));
    await user.click(await screen.findByRole("button", { name: "Open: Old" }));
    expect(await screen.findByText("old thoughts")).toBeInTheDocument();
  }, 40_000);

  it("never replaces a key it did not know about, and forgets a new key the server refused", async () => {
    vaultMock("PUT", "/vault/keys/me", { public_key: (await crypto.generateIdentity()).publicKeyB64 }, "u_ada");
    vi.spyOn(vault, "getKey").mockRejectedValueOnce(new ApiError(503, "busy")); // the page's first look fails
    const put = vi.spyOn(vault, "putMyKey");
    const user = userEvent.setup();
    page();
    await user.type(await screen.findByLabelText(/Passphrase \(12\+/), PASS);
    await user.type(screen.getByLabelText("Repeat passphrase"), PASS);
    await user.click(screen.getByRole("button", { name: "Set up my vault" }));
    expect(await screen.findByText(/tick the box if you want to replace it/)).toBeInTheDocument();
    expect(put).not.toHaveBeenCalled();
    put.mockRejectedValueOnce(new ApiError(401, "Sign in again", { code: "reauth_required" }));
    await user.click(screen.getByLabelText("Replace my vault key"));
    await user.click(screen.getByRole("button", { name: "Make a new key" }));
    expect(await screen.findByRole("button", { name: "Sign in again" })).toBeInTheDocument();
    expect(await crypto.loadWrappedIdentity("u_ada")).toBeNull();
  }, 40_000);
});
