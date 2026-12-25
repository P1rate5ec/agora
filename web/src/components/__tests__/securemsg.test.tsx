import { IDBFactory } from "fake-indexeddb";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockSecureServer, resetSecuremsg } from "@/lib/api/mock/securemsg";
import type { SecureConfig } from "@/lib/api/securemsg";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { closeKeystore } from "@/lib/keystore/keystore";
import { SecureDevice } from "@/lib/securemsg/client";
import * as db from "@/lib/securemsg/db";
import { setKdfCostForTests } from "@/lib/securemsg/kdf";
import { DeviceSetup } from "../securemsg/DeviceSetup";
import { expiryText } from "../securemsg/SecureInbox";
import SecureMessagesPage from "@/app/(app)/secure/page";
import { chooseOption } from "@/test/select";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/secure", useSearchParams: () => new URLSearchParams() }));

const PASS = "ada passphrase 456 long";
const PQ = "agora-e2e/v1" as const; // openpgp.js cannot load in jsdom; its flows are covered in lib/securemsg/__tests__
const CFG: SecureConfig = { suites: ["openpgp"], default_suite: "openpgp", pq_enabled: false, retention_days: 14, max_devices: 10, min_expiry_seconds: 60,
  message_format: "agora-pgp/v2", max_group_members: 10, recovery_wait_hours: 72, max_device_name: 40, neutral_user_id: "Agora member", max_body_bytes: 100000 };

beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); resetSecuremsg({ pq: true }); setKdfCostForTests({ m: 32, t: 1, p: 1 });
  // Tabs of one browser tell each other about changes; another browser never hears them.
  const { signal, onSignal } = db;
  vi.spyOn(db, "signal").mockImplementation((...a) => { if (!away) signal(...a); });
  vi.spyOn(db, "onSignal").mockImplementation((...a) => (away ? () => undefined : onSignal(...a)));
});
let away = false;
afterEach(async () => { await db.closeDb(); });

/** Run something in another browser profile (its own storage). */
function otherBrowser() {
  const idb = new IDBFactory();
  return async <T,>(fn: () => Promise<T>): Promise<T> => {
    const before = globalThis.indexedDB;
    await closeKeystore(); await db.closeDb();
    globalThis.indexedDB = idb;
    away = true;
    try { return await fn(); } finally { away = false; await closeKeystore(); await db.closeDb(); globalThis.indexedDB = before; }
  };
}
const device = (userId: string, name = "Laptop") => SecureDevice.create({ api: mockSecureServer().apiFor(userId), userId, mode: PQ, passphrase: PASS, name });
const ada = { user_id: "u_ada", display_name: "Ada" };

/** Ada has a device in this browser already; the page starts locked and this unlocks it. */
async function openApp(before?: (d: SecureDevice) => Promise<void>) {
  const d = await device("u_ada");
  await before?.(d);
  d.close();
  setSession(devSession("u_ada"));
  const user = userEvent.setup();
  render(<AuthProvider><SecureMessagesPage /></AuthProvider>);
  await user.type(await screen.findByLabelText("Passphrase"), PASS);
  await user.click(screen.getByRole("button", { name: "Unlock" }));
  await screen.findByRole("button", { name: "New conversation" }, { timeout: 10_000 });
  return user;
}
const check = async (user: ReturnType<typeof userEvent.setup>) => { await user.click(await screen.findByRole("button", { name: "Check for messages" })); };
const openLin = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.click(await screen.findByRole("button", { name: /Lin Haoran/ }));
  return screen.findByRole("region", { name: /Conversation with Lin Haoran/ });
};
/** Lin writes to Ada, so the conversation exists on both sides. */
async function linWrites(lin: SecureDevice, body: string, ttl = 0) {
  const { thread } = await lin.openDirect(ada);
  await lin.send(thread, body, { ttl });
}

describe("Secure messages: device setup", () => {
  it("offers only the standard mode while the server has post-quantum off, and refuses a weak passphrase", async () => {
    const create = vi.spyOn(SecureDevice, "create").mockResolvedValue({} as SecureDevice);
    const onReady = vi.fn();
    const user = userEvent.setup();
    render(<DeviceSetup userId="u_ada" config={CFG} onReady={onReady} />);
    expect(await screen.findByText(/private key never leaves this device/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Encryption")).toBeNull();
    await user.type(screen.getByLabelText(/^Passphrase \(at least/), "short");
    await user.type(screen.getByLabelText("Passphrase again"), "short");
    await user.click(screen.getByRole("button", { name: /Create keys/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 12/);
    expect(create).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText(/^Passphrase \(at least/));
    await user.clear(screen.getByLabelText("Passphrase again"));
    await user.type(screen.getByLabelText(/^Passphrase \(at least/), PASS);
    await user.type(screen.getByLabelText("Passphrase again"), PASS);
    await user.click(screen.getByRole("button", { name: /Create keys/ }));
    await waitFor(() => expect(onReady).toHaveBeenCalled());
    expect(create).toHaveBeenCalledWith(expect.objectContaining({ mode: "openpgp", userId: "u_ada", passphrase: PASS }));
  });

  it("offers the post-quantum mode when the API says it is enabled", async () => {
    render(<DeviceSetup userId="u_ada" config={{ ...CFG, suites: [PQ, "openpgp"], pq_enabled: true }} onReady={vi.fn()} />);
    fireEvent.click(await screen.findByLabelText("Encryption"));
    expect(screen.getAllByRole("option").map((o) => o.querySelector(".kit-option-text")?.textContent)).toEqual(["Post-quantum (preview)", "Standard (OpenPGP)"]);
  });

  it("own PGP key: shows what is left out before anything is published", async () => {
    const pgp = await import("@/lib/securemsg/pgp");
    vi.spyOn(pgp, "importKey").mockResolvedValue({ removed: ["Real Name <real@example.org>"], expires: null, algorithm: "ed25519", publicKey: "PUBLIC-ONLY", privateKey: "SECRET", fpr: "ab".repeat(32) } as never);
    const create = vi.spyOn(SecureDevice, "create").mockResolvedValue({} as SecureDevice);
    const user = userEvent.setup();
    render(<DeviceSetup userId="u_ada" config={CFG} onReady={vi.fn()} />);
    await user.click(await screen.findByRole("radio", { name: "My PGP key" }));
    await user.type(screen.getByLabelText(/Your private key/), "armored");
    await user.click(screen.getByRole("button", { name: "Check this key" }));
    const form = await screen.findByRole("form", { name: "Publish the nameless copy" });
    expect(form).toHaveTextContent("Real Name <real@example.org>");
    expect(form).toHaveTextContent("PUBLIC-ONLY");
    expect(form).not.toHaveTextContent("SECRET");
    expect(create).not.toHaveBeenCalled();
  });
});

describe("Secure messages: the whole screen", () => {
  it("sets up, receives, replies and verifies; nothing readable is stored or sent", async () => {
    const lin = await device("u_lin");
    setSession(devSession("u_ada"));
    const user = userEvent.setup();
    render(<AuthProvider><SecureMessagesPage /></AuthProvider>);
    expect(screen.getByText(/encrypted on your device before they reach Agora/)).toBeInTheDocument();
    expect(screen.getByText(/not yet checked by outside security experts/)).toBeInTheDocument();
    await chooseOption(await screen.findByLabelText("Encryption"), PQ, user);
    await user.type(screen.getByLabelText(/^Passphrase \(at least/), PASS);
    await user.type(screen.getByLabelText("Passphrase again"), PASS);
    await user.click(screen.getByRole("button", { name: /Create keys/ }));
    await screen.findByRole("button", { name: "New conversation" }, { timeout: 20_000 });
    await linWrites(lin, "meet at the poster session", 3600);
    expect(JSON.stringify(mockSecureServer().deliveries())).not.toContain("poster");
    await check(user);
    const thread = await openLin(user);
    expect(await within(thread).findByText("meet at the poster session")).toBeInTheDocument();
    expect(within(thread).getByText(/Disappears in (60 min|1 h)/)).toBeInTheDocument();
    await user.click(within(thread).getByRole("button", { name: "Conversation details" }));
    const sheet = await screen.findByRole("dialog");
    await lin.check(["u_ada"]);
    expect((await within(sheet).findByRole("group", { name: "Safety number" })).textContent).toBe(lin.contact("u_ada").safety_number!.replace(/ /g, ""));
    await user.click(within(sheet).getByRole("button", { name: /mark verified/ }));
    expect(await within(sheet).findByText("Verified")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await user.type(within(thread).getByLabelText("Message"), "see you there");
    await user.click(within(thread).getByRole("button", { name: "Send encrypted" }));
    expect(await within(thread).findByText("see you there")).toBeInTheDocument();
    await within(thread).findByText("Sent");
    expect(await lin.sync()).toMatchObject({ received: 1, rejected: {} });
    expect((await lin.messages("d:u_ada")).items.map((m) => m.body)).toEqual(["meet at the poster session", "see you there"]);
    expect(JSON.stringify({ ...window.localStorage })).not.toMatch(/poster|see you there/);
    expect(document.body.textContent).not.toMatch(/u_lin|u_ada/);
  }, 60_000);

  it("a contact's new device: the warning shows without opening anything, sending is blocked, accepting unblocks", async () => {
    const lin = await device("u_lin");
    await otherBrowser()(() => device("u_lin", "Phone"));
    const user = await openApp();
    await linWrites(lin, "first");
    await check(user);
    let thread = await openLin(user);
    await within(thread).findByText("first");
    await lin.approve((await lin.myDevices()).find((x) => x.trust === "pending")!);
    await user.type(within(thread).getByLabelText("Message"), "draft to keep");
    await user.click(within(thread).getByRole("button", { name: "Send encrypted" }));
    const review = await screen.findByRole("alert", { name: "Review the keys of Lin Haoran" });
    expect(review).toHaveTextContent(/added a new device/);
    expect(review).toHaveTextContent(/Nothing is sent to Lin Haoran until you decide/);
    thread = screen.getByRole("region", { name: /Conversation with Lin Haoran/ });
    expect(within(thread).getByLabelText("Message")).toBeDisabled();
    expect(within(thread).getByLabelText("Message")).toHaveValue("draft to keep");
    expect(mockSecureServer().deliveries()).toHaveLength(0);
    await user.click(within(review).getByRole("button", { name: "Accept without comparing" }));
    await user.click(await screen.findByRole("button", { name: "Accept" }));
    await waitFor(() => expect(screen.queryByRole("alert", { name: /Review the keys/ })).toBeNull());
    await user.click(within(thread).getByRole("button", { name: "Send encrypted" }));
    await waitFor(() => expect(mockSecureServer().deliveries()).toHaveLength(2));
  }, 60_000);

  it("a verified contact who starts over: stronger warning, no way to accept without comparing", async () => {
    mockSecureServer().setWaitHours(0);
    const lin = await device("u_lin");
    const user = await openApp(async (me) => {
      await me.openDirect({ user_id: "u_lin", display_name: "Lin Haoran" });
      await me.check(["u_lin"]);
      await me.verify("u_lin", me.contact("u_lin").devices.map((d) => d.fpr));
      expect(me.contact("u_lin").status).toBe("verified");
      lin.close();
      await otherBrowser()(async () => { const d = await device("u_lin", "New laptop"); await d.recover(); await d.finishRecovery(); });
    });
    await openLin(user);
    const review = await screen.findByRole("alert", { name: "Review the keys of Lin Haoran" });
    expect(review).toHaveClass("is-strong");
    expect(review).toHaveTextContent(/started over with new keys/);
    expect(review).toHaveTextContent(/You had verified Lin Haoran/);
    expect(within(review).queryByRole("button", { name: /Accept without/ })).toBeNull();
    await user.click(within(review).getByRole("button", { name: "Compare the number" }));
    expect(within(review).getByRole("group", { name: "Safety number" })).toBeInTheDocument();
    await user.click(within(review).getByRole("button", { name: "The numbers match" }));
    await waitFor(() => expect(screen.queryByRole("alert", { name: /Review the keys/ })).toBeNull());
    expect(screen.getAllByText("Verified").length).toBeGreaterThan(0);
  }, 60_000);

  it("messages from a key not accepted are kept aside, unread, and appear after accepting", async () => {
    const lin = await device("u_lin");
    const user = await openApp(async (me) => {
      await linWrites(lin, "known key");
      await me.sync();
      const phone = otherBrowser();
      const two = await phone(() => device("u_lin", "Phone"));
      await lin.approve((await lin.myDevices()).find((x) => x.trust === "pending")!);
      await phone(async () => { await two.myDevices(); await linWrites(two, "from the new phone"); });
    });
    await user.click(await screen.findByRole("button", { name: /1 message kept aside/ }));
    const panel = await screen.findByRole("region", { name: "Messages kept aside" });
    expect(await within(panel).findByText(/said to be from Lin Haoran/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("from the new phone");
    await user.click(within(panel).getByRole("button", { name: "Review the keys" }));
    const review = await screen.findByRole("alert", { name: "Review the keys of Lin Haoran" });
    await user.click(within(review).getByRole("button", { name: "Accept without comparing" }));
    await user.click(await screen.findByRole("button", { name: "Accept" }));
    expect((await screen.findAllByText("from the new phone")).length).toBeGreaterThan(0);
  }, 60_000);

  it("a new device of my own waits until I approve it on the first one", async () => {
    let second!: SecureDevice;
    const user = await openApp(async () => { second = await otherBrowser()(() => device("u_ada", "Ada's phone")); });
    await user.click(await screen.findByRole("button", { name: /A new device on your account/ }));
    const panel = await screen.findByRole("region", { name: "My devices" });
    const row = (await within(panel).findByText("Ada's phone")).closest("li")!;
    expect(within(row).getByText("Waiting for you")).toBeInTheDocument();
    expect(mockSecureServer().devices().find((d) => d.device_id === second.deviceId)!.state).toBe("pending");
    await user.click(within(row).getByRole("button", { name: "Approve" }));
    await user.click(await screen.findByRole("button", { name: "They match" }));
    expect(await within(panel).findByText("Accepted")).toBeInTheDocument();
    expect(mockSecureServer().devices().find((d) => d.device_id === second.deviceId)!.state).toBe("active");
  }, 60_000);

  it("a browser that is not approved yet shows how to approve it, and moves on by itself", async () => {
    const first = otherBrowser();
    await first(() => device("u_ada", "First"));
    const mine = await device("u_ada", "This one");
    mine.close();
    setSession(devSession("u_ada"));
    const user = userEvent.setup();
    render(<AuthProvider><SecureMessagesPage /></AuthProvider>);
    await user.type(await screen.findByLabelText("Passphrase"), PASS);
    await user.click(screen.getByRole("button", { name: "Unlock" }));
    expect(await screen.findByRole("region", { name: "Approve this device" }, { timeout: 10_000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New conversation" })).toBeNull();
    // Approved elsewhere (the signing itself is covered in lib/securemsg/__tests__).
    mockSecureServer().tamper((o) => { o.devices.find((d) => d.device_id === mine.deviceId)!.state = "active"; });
    expect(await screen.findByRole("button", { name: "New conversation" }, { timeout: 12_000 })).toBeInTheDocument();
  }, 60_000);

  it("small group: the invited person sees who is in it before joining; the title never reaches Agora", async () => {
    const lin = await device("u_lin");
    const user = await openApp();
    await lin.startGroup(["u_ada", "u_mika"], "Plankton reading group");
    await check(user);
    const invite = await screen.findByRole("region", { name: "Group invitation" });
    expect(invite).toHaveTextContent(/Lin Haoran invites you to a group/);
    await user.click(within(invite).getByRole("button", { name: "Join" }));
    expect(await screen.findByRole("region", { name: /^Conversation with/ })).toBeInTheDocument();
    await lin.sync();
    const g = lin.conversations().find((c) => c.kind === "group")!;
    await lin.send(g.thread, "welcome", { skipMissing: true });
    expect(JSON.stringify(mockSecureServer().deliveries())).not.toContain("Plankton");
    await check(user);
    expect((await screen.findAllByText("welcome")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText("Plankton reading group")).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/u_lin|u_mika/);
  }, 60_000);

  it("reports only the messages the member ticks", async () => {
    const lin = await device("u_lin");
    const user = await openApp();
    await linWrites(lin, "buy my book");
    await lin.send("d:u_ada", "unrelated private line");
    await check(user);
    const thread = await openLin(user);
    await user.click(within(thread).getByRole("button", { name: "Conversation details" }));
    await user.click(await screen.findByRole("button", { name: "Report Lin Haoran" }));
    const form = await screen.findByRole("form", { name: "Report Lin Haoran" });
    await user.click(await within(form).findByRole("checkbox", { name: "buy my book" }));
    await user.click(within(form).getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(/Report sent/)).toBeInTheDocument();
    const sent = mockSecureServer().reports();
    expect(sent).toHaveLength(1);
    expect(JSON.stringify(sent)).toContain("buy my book");
    expect(JSON.stringify(sent)).not.toContain("unrelated");
  }, 60_000);

  it("locks after nothing happened for the chosen time", async () => {
    await openApp();
    const real = Date.now();
    vi.spyOn(Date, "now").mockReturnValue(real + 16 * 60_000);
    act(() => { window.dispatchEvent(new Event("focus")); });
    expect(await screen.findByText(/Locked because nothing happened/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New conversation" })).toBeNull();
  }, 60_000);

  it("formats expiry times", () => {
    expect(expiryText(10 * 86400_000, 0)).toBe("Disappears in 10 d");
    expect(expiryText(null)).toBeNull();
  });
});

describe("Secure messages: backup", () => {
  it("saves one locked file; a fresh browser brings the messages back from it", async () => {
    const lin = await device("u_lin");
    const files: Blob[] = [];
    URL.createObjectURL = vi.fn((b: Blob) => { files.push(b); return "blob:x"; }) as never;
    URL.revokeObjectURL = vi.fn();
    const user = await openApp();
    await linWrites(lin, "keep this result safe");
    await check(user);
    await screen.findByRole("button", { name: /Lin Haoran/ });
    await user.click(screen.getByRole("button", { name: "Backup and settings" }));
    const form = await screen.findByRole("form", { name: "Make a backup" });
    await user.type(within(form).getByLabelText(/^Passphrase for the backup file/), "another long secret 9");
    await user.type(within(form).getByLabelText(/again/), "another long secret 9");
    await user.click(within(form).getByRole("button", { name: "Save backup file" }));
    expect(await screen.findByText(/Backup saved/)).toBeInTheDocument();
    const saved = await new Promise<string>((ok) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.readAsText(files[0]!); });
    expect(saved).not.toMatch(/keep this result|Lin Haoran/);
    const { openBackup } = await import("@/lib/securemsg/backup");
    const fresh = otherBrowser();
    await fresh(async () => {
      const r = await SecureDevice.restore({ api: mockSecureServer().apiFor("u_ada"), userId: "u_ada", data: await openBackup(saved, "another long secret 9"), passphrase: PASS, name: "New laptop" });
      expect((await r.device.messages("d:u_lin")).items.map((m) => m.body)).toEqual(["keep this result safe"]);
    });
  }, 60_000);
});
