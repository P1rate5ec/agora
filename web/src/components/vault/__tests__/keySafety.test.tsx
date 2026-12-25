/** The ways a vault key, a recovery key or a time stamp could be lost, swapped or made up. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { vaultMock } from "@/lib/api/mock/vault";
import { mockStaleSignIn, vaultBackupMock } from "@/lib/api/mock/vaultbackup";
import { requests } from "@/lib/api/requests";
import { vault as vaultApi } from "@/lib/api/vault";
import { vaultBackup } from "@/lib/api/vaultbackup";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { encryptBackup, formatRecoveryKey, generateRecoveryKey, loadTempIdentity, makeShareEnvelopes, newTempIdentity, revealIdentity, saveTempIdentity } from "@/lib/crypto/recovery";
import { commitment, exportIdentity, generateIdentity, KDF_ITERATIONS, loadOldIdentities, loadWrappedIdentity, randomBytes, rewrapIdentity, saveWrappedIdentity, sha256Hex, unwrapKey, type WrappedIdentity } from "@/lib/vault/crypto";
import { makeProof } from "@/lib/vault/entries";
import { fingerprint } from "@/lib/vault/fingerprint";
import { BackupNudge } from "../BackupNudge";
import { ProofCheck } from "../EntryProof";
import { VaultRecoverySection } from "../KeyBackup";
import { VaultKeyPanel } from "../VaultKeyPanel";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/settings", useSearchParams: () => new URLSearchParams() }));
vi.mock("@/lib/vault/keyChange", async (orig) => ({ ...(await orig<typeof import("@/lib/vault/keyChange")>()), startReauth: vi.fn() }));

const PASS = "correct horse battery";
const ME = "u_ada";

async function myKey() {
  const id = await generateIdentity();
  const w = await exportIdentity(id, PASS, 1000);
  return { id, w, vault: await revealIdentity(w, PASS) };
}
type MyKey = Awaited<ReturnType<typeof myKey>>;
async function use(k: MyKey) {
  await saveWrappedIdentity(ME, k.w);
  const now = vaultMock("GET", `/vault/keys/${ME}`, undefined, ME).out as { fingerprint: string } | undefined;
  vaultMock("PUT", "/vault/keys/me", { public_key: k.id.publicKeyB64, expected_fingerprint: now?.fingerprint }, ME);
}
const stored = () => vaultBackupMock("GET", "/vault/keys/me/backup", undefined, ME).out as { key_check: string; key_fingerprint: string; previous: { key_check: string }[] } | undefined;
async function backUp(k: MyKey) {
  const key = generateRecoveryKey();
  const body = await encryptBackup(key, ME, { v: 1, created: "", vault: k.vault });
  vaultBackupMock("PUT", "/vault/keys/me/backup", { ...body, key_fingerprint: fingerprint(k.id.publicKeyB64), expected_key_check: stored()?.key_check }, ME);
  return key;
}
async function contacts(n = 3) {
  const ids = await Promise.all(Array.from({ length: n }, () => generateIdentity()));
  ids.forEach((id, i) => vaultMock("PUT", "/vault/keys/me", { public_key: id.publicKeyB64 }, `u_c${i}`));
  vi.spyOn(requests, "connections").mockResolvedValue(ids.map((_, i) => ({ user_id: `u_c${i}`, display_name: `Contact ${i}`, conversation_id: null })) as never);
  return ids;
}
const newKeyFor = (uid: string, old: string, pub: string) => vaultMock("PUT", "/vault/keys/me", { public_key: pub, expected_fingerprint: fingerprint(old) }, uid);
const settings = () => render(<AuthProvider><VaultRecoverySection iterations={1000} /></AuthProvider>);

beforeEach(() => { resetMock(); setSession(devSession(ME)); setMockMode(true); });
afterEach(() => { vi.restoreAllMocks(); setMockMode(null); });

describe("trusted contacts", () => {
  it("a changed key needs a yes, and exactly the key shown gets the piece", async () => {
    const me = await myKey();
    await use(me);
    const ids = await contacts();
    const key = await backUp(me);
    vaultMock("POST", "/vault/keys/u_c0/verify", { fingerprint: fingerprint(ids[0]!.publicKeyB64) }, ME);
    const other = await generateIdentity();
    newKeyFor("u_c0", ids[0]!.publicKeyB64, other.publicKeyB64);
    const put = vi.spyOn(vaultBackup, "putContacts");
    const user = userEvent.setup();
    const { container } = settings();
    for (const n of ["Contact 0", "Contact 1", "Contact 2"]) await user.click(await screen.findByLabelText(n));
    expect(await screen.findByText(/Contact 0's vault key changed since you checked it/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Your recovery key"), await formatRecoveryKey(key));
    const save = screen.getByRole("button", { name: "Save trusted contacts" });
    await waitFor(() => expect(screen.getAllByLabelText("Safety number")).toHaveLength(3));
    expect(save).toBeDisabled();
    expect((await axe.run(container, { rules: { "color-contrast": { enabled: false } } })).violations).toEqual([]);
    await user.click(screen.getByLabelText(/I compared the safety number with Contact 0/));
    await user.click(save);
    expect(await screen.findByText(/Any 2 of these 3 people/)).toBeInTheDocument();
    const [first] = put.mock.calls[0]![1];
    expect(first).toMatchObject({ contact_id: "u_c0", recipient_fingerprint: fingerprint(other.publicKeyB64), acknowledge_key_change: true });
    expect(await unwrapKey(first!.envelope, other)).toBeTruthy();
    expect(put.mock.calls[0]![1][1]).toMatchObject({ acknowledge_key_change: false });
  }, 30_000);

  it("looks again when a key changes while I am choosing, and says when a piece became useless", async () => {
    const me = await myKey();
    await use(me);
    const ids = await contacts();
    const key = await backUp(me);
    const user = userEvent.setup();
    const view = settings();
    for (const n of ["Contact 0", "Contact 1", "Contact 2"]) await user.click(await screen.findByLabelText(n));
    await user.type(screen.getByLabelText("Your recovery key"), await formatRecoveryKey(key));
    const save = screen.getByRole("button", { name: "Save trusted contacts" });
    await waitFor(() => expect(save).toBeEnabled());
    const second = (await generateIdentity()).publicKeyB64;
    newKeyFor("u_c1", ids[1]!.publicKeyB64, second);
    await user.click(save);
    expect(await screen.findByText(/Contact 1 changed their vault key/)).toBeInTheDocument();
    await user.click(screen.getByLabelText(/I compared the safety number with Contact 1/));
    await waitFor(() => expect(save).toBeEnabled());
    await user.click(save);
    await screen.findByText(/Any 2 of these 3 people/);
    view.unmount();
    newKeyFor("u_c1", second, (await generateIdentity()).publicKeyB64);
    settings();
    expect(await screen.findByText(/u_c1 can no longer help, because their vault key changed/)).toBeInTheDocument();
  }, 30_000);
});

describe("the recovery key", () => {
  async function makeNew(user: ReturnType<typeof userEvent.setup>) {
    await user.type(await screen.findByLabelText("Your vault passphrase"), PASS);
    await user.click(screen.getByRole("button", { name: /recovery key$/ }));
  }
  async function confirmIt(user: ReturnType<typeof userEvent.setup>) {
    const groups = (await screen.findByTestId("recovery-key")).textContent!.split("-");
    const n = Number(/group (\d+)/.exec(screen.getByText(/type group \d+/).textContent!)![1]);
    await user.type(screen.getByLabelText(/type group/), groups[n - 1]!);
    await user.click(screen.getByRole("button", { name: "I saved it, turn on recovery" }));
    await screen.findByText(/Recovery key saved/);
  }

  it("for a new vault key keeps the backup of the old one, which still brings the old key back beside the new", async () => {
    const [a, b] = [await myKey(), await myKey()];
    await use(a);
    const keyA = await backUp(a);
    await use(b);
    const user = userEvent.setup();
    settings();
    await makeNew(user);
    expect(await screen.findByText(/belongs to an earlier vault key. Keep it too/)).toBeInTheDocument();
    await confirmIt(user);
    expect(stored()!.key_fingerprint).toBe(fingerprint(b.id.publicKeyB64));
    expect(stored()!.previous).toHaveLength(1);
    expect(screen.getByText(/One backup of an earlier vault key is kept/)).toBeInTheDocument();

    const { forgetWrappedIdentity } = await import("@/lib/vault/crypto");
    await forgetWrappedIdentity(ME);
    await saveWrappedIdentity(ME, b.w);
    await user.click(screen.getByText("Restore with my recovery key"));
    const form = screen.getByRole("form", { name: "Restore with recovery key" });
    await user.type(within(form).getByLabelText("Recovery key"), await formatRecoveryKey(keyA));
    await user.type(within(form).getByLabelText(/^New passphrase/), "new device pass");
    await user.type(within(form).getByLabelText("Repeat new passphrase"), "new device pass");
    await user.click(within(form).getByRole("button", { name: "Restore my vault key" }));
    expect(await screen.findByText(/belongs to an earlier vault key of yours/, {}, { timeout: 10_000 })).toBeInTheDocument();
    expect((await loadWrappedIdentity(ME))!.public_key).toBe(b.id.publicKeyB64);
    expect((await loadOldIdentities(ME)).map((w) => w.public_key)).toEqual([a.id.publicKeyB64]);
  }, 40_000);

  it("asks for a fresh sign-in before a replacement is shown, not after it was written down", async () => {
    const a = await myKey();
    await use(a);
    await backUp(a);
    mockStaleSignIn();
    const user = userEvent.setup();
    settings();
    await makeNew(user);
    expect(await screen.findByRole("button", { name: "Sign in again" })).toBeInTheDocument();
    expect(screen.queryByTestId("recovery-key")).toBeNull();
  }, 30_000);

  it("replaces nothing that another device made since the page loaded", async () => {
    const a = await myKey();
    await use(a);
    const user = userEvent.setup();
    settings();
    await screen.findByText(/No recovery key yet/);
    await backUp(a);
    const before = stored()!.key_check;
    await makeNew(user);
    expect(await screen.findByText(/changed on another device/)).toBeInTheDocument();
    expect(stored()!.key_check).toBe(before);
  }, 30_000);

  it("is out of date only when it holds another key, whatever the dates say", async () => {
    const [a, b] = [await myKey(), await myKey()];
    await use(a);
    await backUp(a);
    await use(b);
    const { unmount } = render(<BackupNudge publicKey={b.id.publicKeyB64} />);
    expect(await screen.findByText(/cannot bring this one back/)).toBeInTheDocument();
    unmount();
    await use(a); // restored and registered again: newer than its own backup
    render(<><BackupNudge publicKey={a.id.publicKeyB64} /><p>there</p></>);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("note")).toBeNull();
  });
});

describe("a recovery request", () => {
  it("is never started, and its key never replaced, while it is unknown whether one is open", async () => {
    const a = await myKey();
    await use(a);
    const key = await backUp(a);
    const ids = await contacts();
    vaultBackupMock("PUT", "/vault/recovery/contacts", { threshold: 2, shares: await makeShareEnvelopes(key, ME, 2, ids.map((c, i) => ({ id: `u_c${i}`, publicKeyB64: c.publicKeyB64 }))) }, ME);
    const temp = await newTempIdentity();
    await saveTempIdentity(ME, temp);
    vaultBackupMock("POST", "/vault/recovery/requests", { temp_public_key: temp.publicKeyB64 }, ME);
    const load = vi.spyOn(vaultBackup, "myRequest").mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    settings();
    await user.click(await screen.findByText("Restore with help from my trusted contacts"));
    expect(await screen.findByText(/Could not check whether you already have an open request/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask my trusted contacts" })).toBeNull();
    load.mockRestore();
    await user.click(screen.getByRole("button", { name: /try again|retry/i }));
    expect(await screen.findByTestId("safety-code")).toBeInTheDocument();
    expect((await loadTempIdentity(ME))!.publicKeyB64).toBe(temp.publicKeyB64);
  }, 30_000);

  it("that Agora refuses leaves the key of the open one alone", async () => {
    const temp = await newTempIdentity();
    await saveTempIdentity(ME, temp);
    await use(await myKey());
    vi.spyOn(vaultBackup, "createRequest").mockRejectedValue(new Error("you already have an open recovery request"));
    const user = userEvent.setup();
    settings();
    await user.click(await screen.findByText("Restore with help from my trusted contacts"));
    await user.click(await screen.findByRole("button", { name: "Ask my trusted contacts" }));
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByText(/already have an open/)).toBeInTheDocument();
    expect((await loadTempIdentity(ME))!.publicKeyB64).toBe(temp.publicKeyB64);
  });
});

describe("a proof file", () => {
  const at = "2001-01-01T00:00:00+00:00";
  async function check(proof: string) {
    const user = userEvent.setup();
    render(<ProofCheck />);
    await user.click(screen.getByText("Check a proof file"));
    await user.upload(screen.getByLabelText("Proof file"), new File([proof], "p.json", { type: "application/json" }));
    await user.upload(screen.getByLabelText("Original content"), new File(["stolen idea"], "c.txt"));
    await user.click(screen.getByRole("button", { name: "Check" }));
    return (await screen.findByRole("status")).textContent!;
  }
  async function madeUp() {
    const [pt, salt] = [new TextEncoder().encode("stolen idea"), randomBytes(32)];
    const sha = await commitment(pt, salt);
    const h = await sha256Hex(new TextEncoder().encode(["agora-seal-chain/v1", 1, "00", sha, "x", at].join("|")));
    return JSON.stringify(makeProof({ sha256: sha, commit_alg: "hmac-sha256-salted/v2" }, salt, { proofs: [
      { method: "local_chain", data: { seq: 1, prev_hash: "00", sha256: sha, seal_id: "x", at, entry_hash: h } }, { method: "rfc3161", status: "complete" }] }));
  }

  it("made up offline proves no date and no outside confirmation", async () => {
    const said = await check(await madeUp());
    expect(said).toMatch(/record does not have this time stamp/);
    expect(said).not.toMatch(/2001|confirm|outside/i);
  });
  it("is called unverified when Agora cannot be asked", async () => {
    vi.spyOn(vaultApi, "checkProof").mockRejectedValue(new Error("offline"));
    expect(await check(await madeUp())).toMatch(/date is unverified/);
  });
  it("counts once the record says the same", async () => {
    vi.spyOn(vaultApi, "checkProof").mockResolvedValue({ recorded: true, at: "2026-12-01T10:00:00+00:00", outside: "none" });
    expect(await check(await madeUp())).toMatch(/record confirms the time: .*2026.*No outside time service/);
  });
});

describe("the passphrase", () => {
  /** A blob as an older version made it (8+ characters were enough). */
  async function weak(k: MyKey, pass: string): Promise<WrappedIdentity> {
    const enc = new TextEncoder();
    const [salt, nonce] = [randomBytes(16), randomBytes(12)];
    const strong = await rewrapIdentity(k.w, PASS, PASS, 1000);
    const b64 = (x: Uint8Array) => btoa(String.fromCharCode(...x));
    const un = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
    const kdf = async (p: string, s: Uint8Array<ArrayBuffer>) => crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: s, iterations: 1000 },
      await crypto.subtle.importKey("raw", enc.encode(p), "PBKDF2", false, ["deriveKey"]), { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    const aad = enc.encode("agora-vault/v1|identity");
    const jwk = await crypto.subtle.decrypt({ name: "AES-GCM", iv: un(strong.nonce), additionalData: aad }, await kdf(PASS, un(strong.salt)), un(strong.ct));
    const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: aad }, await kdf(pass, salt), jwk);
    return { ...strong, salt: b64(salt), nonce: b64(nonce), ct: b64(new Uint8Array(ct)) };
  }
  async function unlock(pass: string) {
    const user = userEvent.setup();
    const { useState } = await import("react");
    const Panel = () => { const [id, setId] = useState<never | null>(null); return <VaultKeyPanel identity={id} onIdentity={(x) => setId(x as never)} />; };
    render(<AuthProvider><Panel /></AuthProvider>);
    await user.type(await screen.findByLabelText("Passphrase"), pass);
    await user.click(screen.getByRole("button", { name: "Unlock" }));
    await screen.findByText("Your vault key is unlocked", {}, { timeout: 15_000 });
    return user;
  }

  it("must be 12 characters when new", async () => {
    const id = await generateIdentity();
    await expect(exportIdentity(id, "eleven char", 1000)).rejects.toThrow(/at least 12/);
  });
  it("of 8 still opens an old key, and a longer one is asked for", async () => {
    const k = await myKey();
    await use(k);
    await saveWrappedIdentity(ME, await weak(k, "old pass"));
    const user = await unlock("old pass");
    expect(screen.getByText(/Your passphrase is short/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Your passphrase now"), "old pass");
    await user.type(screen.getByLabelText(/^New passphrase/), "a much longer one");
    await user.type(screen.getByLabelText("Repeat new passphrase"), "a much longer one");
    await user.click(screen.getByRole("button", { name: "Change passphrase" }));
    await waitFor(() => expect(screen.queryByText(/Your passphrase is short/)).toBeNull(), { timeout: 15_000 });
    const w = (await loadWrappedIdentity(ME))!;
    expect(w.iterations).toBe(KDF_ITERATIONS);
    expect(await revealIdentity(w, "a much longer one")).toEqual(k.vault);
    expect(await loadOldIdentities(ME)).toEqual([]);
  }, 40_000);
  it("gets the present number of rounds when an older copy is opened", async () => {
    const k = await myKey();
    await use(k);
    await unlock(PASS);
    const w = (await loadWrappedIdentity(ME))!;
    expect(w.iterations).toBe(KDF_ITERATIONS);
    expect(await revealIdentity(w, PASS)).toEqual(k.vault);
  }, 40_000);
});

it("removing the key says that earlier keys go too", async () => {
  await use(await myKey());
  await use(await myKey());
  const user = userEvent.setup();
  render(<AuthProvider><VaultKeyPanel identity={null} onIdentity={vi.fn()} /></AuthProvider>);
  await user.click(await screen.findByRole("button", { name: "Remove from this browser" }));
  expect(screen.getByText(/also removes an earlier key of yours kept here/)).toBeInTheDocument();
});
