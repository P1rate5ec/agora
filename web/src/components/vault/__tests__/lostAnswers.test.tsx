/** Agora did what it was asked and the answer got lost: nothing is lost, done twice, or called wrong. */
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { vaultMock } from "@/lib/api/mock/vault";
import { mockEndRecoveryWait, mockStaleSignIn, vaultBackupMock } from "@/lib/api/mock/vaultbackup";
import { requests } from "@/lib/api/requests";
import { vault as vaultApi } from "@/lib/api/vault";
import { vaultBackup } from "@/lib/api/vaultbackup";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { encryptBackup, generateRecoveryKey, loadTempIdentity, makeShareEnvelopes, newTempIdentity, revealIdentity, rewrapShare, safetyCode, saveTempIdentity } from "@/lib/crypto/recovery";
import * as ks from "@/lib/keystore/keystore";
import { encryptEntry, exportIdentity, forgetWrappedIdentity, generateIdentity, loadWrappedIdentity, saveWrappedIdentity, type Envelope, type Identity } from "@/lib/vault/crypto";
import { fingerprint } from "@/lib/vault/fingerprint";
import { VaultRecoverySection } from "../KeyBackup";
import { VaultEntries } from "../VaultEntries";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/settings", useSearchParams: () => new URLSearchParams() }));

const PASS = "correct horse battery";
const ME = "u_ada";
const LOST = () => new TypeError("Failed to fetch");
beforeEach(() => { resetMock(); setSession(devSession(ME)); setMockMode(true); });
afterEach(() => { vi.restoreAllMocks(); setMockMode(null); });

async function setUp() {
  const id = await generateIdentity();
  const w = await exportIdentity(id, PASS, 1000);
  await saveWrappedIdentity(ME, w);
  vaultMock("PUT", "/vault/keys/me", { public_key: id.publicKeyB64 }, ME);
  const key = generateRecoveryKey();
  vaultBackupMock("PUT", "/vault/keys/me/backup", { ...(await encryptBackup(key, ME, { v: 1, created: "", vault: await revealIdentity(w, PASS) })), key_fingerprint: fingerprint(id.publicKeyB64) }, ME);
  return { id, key };
}
async function withContacts(key: Uint8Array) {
  const ids = await Promise.all([0, 1, 2].map(() => generateIdentity()));
  ids.forEach((id, i) => vaultMock("PUT", "/vault/keys/me", { public_key: id.publicKeyB64 }, `u_c${i}`));
  vaultBackupMock("PUT", "/vault/recovery/contacts", { threshold: 2, shares: await makeShareEnvelopes(key, ME, 2, ids.map((c, i) => ({ id: `u_c${i}`, publicKeyB64: c.publicKeyB64 }))) }, ME);
  return ids;
}
const active = () => (vaultBackupMock("GET", "/vault/keys/me/backup", undefined, ME).out as { key_check: string }).key_check;
const settings = () => { const user = userEvent.setup(); render(<AuthProvider><VaultRecoverySection iterations={1000} /></AuthProvider>); return user; };
type User = ReturnType<typeof userEvent.setup>;
async function typeNewKey(user: User) {
  await user.type(await screen.findByLabelText("Your vault passphrase"), PASS);
  await user.click(screen.getByRole("button", { name: "Replace recovery key" }));
  const groups = (await screen.findByTestId("recovery-key")).textContent!.split("-");
  const n = Number(/group (\d+)/.exec(screen.getByText(/type group/).textContent!)![1]);
  await user.type(screen.getByLabelText(/type group/), groups[n - 1]!);
}
const turnOn = (user: User) => user.click(screen.getByRole("button", { name: /turn on recovery/ }));

it("a new recovery key that was saved is called saved", async () => {
  await setUp();
  const before = active();
  const real = vaultBackup.putBackup;
  vi.spyOn(vaultBackup, "putBackup").mockImplementationOnce(async (b) => { await real(b); throw LOST(); });
  const user = settings();
  await typeNewKey(user);
  await turnOn(user);
  expect(await screen.findByText(/Recovery key saved/)).toBeInTheDocument();
  expect(active()).not.toBe(before);
  expect(screen.queryByRole("alert")).toBeNull();
}, 30_000);

it("while nobody knows, the member keeps the key, and the very same one is sent again", async () => {
  await setUp();
  const real = vaultBackup.putBackup;
  const put = vi.spyOn(vaultBackup, "putBackup").mockImplementationOnce(async (b) => { await real(b); throw LOST(); });
  const user = settings();
  await typeNewKey(user);
  const get = vi.spyOn(vaultBackup, "getBackup").mockRejectedValue(LOST());
  await turnOn(user);
  expect((await screen.findByRole("alert")).textContent).toMatch(/not certain.*Keep it: it may already be active/);
  await user.click(screen.getByRole("button", { name: "Cancel" })); // not thrown away either
  await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
  expect(screen.getByTestId("recovery-key")).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("button", { name: /turn on recovery/ })).toBeEnabled());
  await turnOn(user);
  expect(await screen.findByText(/Recovery key saved/)).toBeInTheDocument();
  expect(put.mock.calls[1]![0]).toEqual(put.mock.calls[0]![0]);
}, 30_000);

it("cancelling after a lost answer looks first, and says what is true", async () => {
  await setUp();
  const before = active();
  const real = vaultBackup.putBackup;
  let arrives = true;
  vi.spyOn(vaultBackup, "putBackup").mockImplementation(async (b) => { if (arrives) await real(b); throw LOST(); });
  const user = settings();
  await typeNewKey(user);
  vi.spyOn(vaultBackup, "getBackup").mockRejectedValueOnce(LOST());
  await turnOn(user);
  await screen.findByRole("alert");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(await screen.findByText(/It was saved after all, and it is active/)).toBeInTheDocument();
  const saved = active();
  expect(saved).not.toBe(before);
  arrives = false;
  await typeNewKey(user);
  await turnOn(user);
  await screen.findByRole("alert");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(await screen.findByText("The new key was not saved.")).toBeInTheDocument();
  expect(active()).toBe(saved);
}, 40_000);

async function askForHelp(user: User) {
  await user.click(await screen.findByText("Restore with help from my trusted contacts"));
  await user.click(await screen.findByRole("button", { name: "Ask my trusted contacts" }));
  await user.click(screen.getByRole("button", { name: "Start" }));
}

it("a request for help can be finished here though its answer got lost", async () => {
  const { id, key } = await setUp();
  const ids = await withContacts(key);
  await saveTempIdentity(ME, await newTempIdentity()); // of a request long ago
  await forgetWrappedIdentity(ME);
  const real = vaultBackup.createRequest;
  let asked = "";
  vi.spyOn(vaultBackup, "createRequest").mockImplementationOnce(async (k) => { asked = k; await real(k); throw LOST(); });
  const user = settings();
  await askForHelp(user);
  expect((await screen.findByTestId("safety-code")).textContent).toBe(await safetyCode(asked));
  expect(await screen.findByText(/Request sent/)).toBeInTheDocument();
  expect((await loadTempIdentity(ME))!.publicKeyB64).toBe(asked);
  const out = vaultBackupMock("GET", "/vault/recovery/requests/mine", undefined, ME).out as { id: string };
  for (const i of [0, 1]) {
    const mine = (vaultBackupMock("GET", "/vault/recovery/requests/incoming", undefined, `u_c${i}`).out as { my_envelope: Envelope }[])[0]!;
    vaultBackupMock("POST", `/vault/recovery/requests/${out.id}/approve`, { envelope: await rewrapShare(mine.my_envelope, ids[i]!, asked, ME) }, `u_c${i}`);
  }
  mockEndRecoveryWait();
  await user.click(screen.getByRole("button", { name: "Refresh" }));
  const form = await screen.findByRole("form", { name: "Finish recovery" });
  await user.type(within(form).getByLabelText(/^New passphrase/), "new device pass");
  await user.type(within(form).getByLabelText("Repeat new passphrase"), "new device pass");
  vi.spyOn(vaultBackup, "complete").mockRejectedValue(LOST()); // the vault key is back all the same
  await user.click(within(form).getByRole("button", { name: "Finish recovery" }));
  expect(await screen.findByText(/Vault key restored on this device.*could not be closed/, {}, { timeout: 10_000 })).toBeInTheDocument();
  expect((await loadWrappedIdentity(ME))!.public_key).toBe(id.publicKeyB64);
}, 40_000);

it("a request is not sent when this browser cannot keep its key", async () => {
  await withContacts((await setUp()).key);
  const create = vi.spyOn(vaultBackup, "createRequest");
  const user = settings();
  await screen.findByRole("button", { name: "Ask my trusted contacts" });
  vi.spyOn(ks, "putCryptoKey").mockRejectedValue(new Error("quota"));
  await askForHelp(user);
  expect(await screen.findByText(/could not keep the key for the request, so nothing was sent/)).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
}, 20_000);

it("changing trusted contacts with an old sign-in offers a new one, before the work and when refused", async () => {
  await withContacts((await setUp()).key);
  const user = settings();
  await user.click(await screen.findByRole("button", { name: "Remove trusted contacts" }));
  mockStaleSignIn();
  await user.click(screen.getByRole("button", { name: "Remove" }));
  expect(await screen.findByText(/changing your trusted contacts needs a fresh sign-in/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign in again" })).toBeInTheDocument();
  expect((vaultBackupMock("GET", "/vault/recovery/contacts", undefined, ME).out as { contacts: unknown[] }).contacts).toHaveLength(3);
}, 20_000);

it("says at the first contact chosen that the sign-in is too old", async () => {
  await setUp();
  vi.spyOn(requests, "connections").mockResolvedValue([0, 1, 2].map((i) => ({ user_id: `u_c${i}`, display_name: `Contact ${i}`, conversation_id: null })) as never);
  mockStaleSignIn();
  const user = settings();
  const box = await screen.findByLabelText("Contact 0");
  expect(screen.queryByText(/needs a fresh sign-in/)).toBeNull(); // no alarm for somebody who only looks
  await user.click(box);
  expect(await screen.findByText(/changing your trusted contacts needs a fresh sign-in/)).toBeInTheDocument();
}, 20_000);

it("an approval sent again is the same piece", async () => {
  await setUp();
  const owner = "u_lin";
  const id = (await loadWrappedIdentity(ME))!;
  const ownerId = await generateIdentity();
  vaultMock("PUT", "/vault/keys/me", { public_key: ownerId.publicKeyB64 }, owner);
  const key = generateRecoveryKey();
  vaultBackupMock("PUT", "/vault/keys/me/backup", { version: 1, ciphertext: "x", nonce: "y", key_check: "z" }, owner);
  const others = await Promise.all([0, 1].map(() => generateIdentity()));
  others.forEach((o, i) => vaultMock("PUT", "/vault/keys/me", { public_key: o.publicKeyB64 }, `u_c${i}`));
  vaultBackupMock("PUT", "/vault/recovery/contacts", { threshold: 2, shares: await makeShareEnvelopes(key, owner, 2,
    [{ id: ME, publicKeyB64: id.public_key }, ...others.map((o, i) => ({ id: `u_c${i}`, publicKeyB64: o.publicKeyB64 }))]) }, owner);
  const temp = await newTempIdentity();
  vaultBackupMock("POST", "/vault/recovery/requests", { temp_public_key: temp.publicKeyB64 }, owner);
  const real = vaultBackup.approve;
  const approve = vi.spyOn(vaultBackup, "approve").mockImplementationOnce(async (r, e) => { await real(r, e); throw LOST(); });
  const user = settings();
  const card = await screen.findByRole("article", { name: /Recovery request from/ });
  await user.click(within(card).getByRole("checkbox"));
  await user.type(within(card).getByLabelText(/Safety code/), await safetyCode(temp.publicKeyB64));
  await user.type(within(card).getByLabelText("Your vault passphrase"), PASS);
  await user.click(within(card).getByRole("button", { name: "Approve" }));
  await within(card).findByRole("alert");
  await user.click(within(card).getByRole("button", { name: "Approve" }));
  expect(await screen.findByText(/Your piece was sent/)).toBeInTheDocument();
  expect(approve.mock.calls[1]).toEqual(approve.mock.calls[0]);
}, 30_000);

async function entry(id: Identity) {
  const { body } = await encryptEntry(new TextEncoder().encode("idea"), id.publicKeyB64, { title: "Idea" });
  return (vaultMock("POST", "/vault/entries", body, ME).out as { id: string }).id;
}

it("a share whose answer got lost shows in the list, and sharing again makes no second one", async () => {
  const { id } = await setUp();
  const friend = await generateIdentity();
  vaultMock("PUT", "/vault/keys/me", { public_key: friend.publicKeyB64 }, "u_lin");
  const eid = await entry(id);
  vi.spyOn(requests, "connections").mockResolvedValue([{ user_id: "u_lin", display_name: "Lin", conversation_id: null }] as never);
  const real = vaultApi.share;
  const share = vi.spyOn(vaultApi, "share").mockImplementationOnce(async (...a) => { await real(...a); throw LOST(); });
  const user = userEvent.setup();
  render(<AuthProvider><VaultEntries identity={id} /></AuthProvider>);
  await user.click(await screen.findByRole("button", { name: "Share: Idea" }));
  const go = await screen.findByRole("button", { name: "Share with Lin" });
  await waitFor(() => expect(go).toBeEnabled());
  await user.click(go);
  expect(await screen.findByText(/did not answer, so Lin may have it already/)).toBeInTheDocument();
  expect(await screen.findByText("Can open it")).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("button", { name: "Share with Lin" })).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "Share with Lin" }));
  expect(await screen.findByText(/Lin can open it until/)).toBeInTheDocument();
  expect(share.mock.calls[1]).toEqual(share.mock.calls[0]);
  expect(vaultMock("GET", `/vault/entries/${eid}/shares`, undefined, ME).out).toHaveLength(1);
}, 20_000);

it("deleting again what is already deleted is no error", async () => {
  const { id } = await setUp();
  await entry(id);
  const real = vaultApi.remove;
  vi.spyOn(vaultApi, "remove").mockImplementationOnce(async (x) => { await real(x); throw new ApiError(404, "entry not found"); });
  const user = userEvent.setup();
  render(<AuthProvider><VaultEntries identity={id} /></AuthProvider>);
  await user.click(await screen.findByRole("button", { name: "Delete" }));
  await user.click(screen.getAllByRole("button", { name: "Delete" }).at(-1)!);
  expect(await screen.findByText("Your vault is empty")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).toBeNull();
}, 20_000);
