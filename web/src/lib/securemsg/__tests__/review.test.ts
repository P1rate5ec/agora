// @vitest-environment node
/** Independent review: a hostile server, hostile contacts and bad luck. Each test plays the attack against real devices. */
import { Browser, PASS, direct, member, person, sendRaw, server, texts } from "./helpers";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as openpgp from "openpgp";
import type { MessageBody } from "@/lib/api/securemsg";
import { SecureDevice } from "../client";
import { randomId, utf8 } from "../base";
import { openBackup } from "../backup";
import * as db from "../db";
import { savedDevice } from "../enroll";
import { fingerprintOf, sealTo } from "../pgp";
import { contactOf } from "../trust";

const T = 60_000;
const HOUR = 3600_000;
const DAY = 24 * HOUR;
const g = globalThis as { indexedDB?: IDBFactory };
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });
const clock = (ms: number) => { vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + ms }); };

describe("a hostile server and my own devices", () => {
  it("cannot slip another key under the fingerprint the member compared", async () => {
    const s = server();
    const [a, evil] = [await member(s, "u_alice"), await member(s, "u_mallory")];
    await member(s, "u_bob");
    await new Browser().run(() => member(s, "u_alice"));
    const row = (await a.myDevices()).find((d) => d.state === "pending")!;
    const real = s.apiFor("u_alice");
    const bad = { ...real,
      approve: async (b: Parameters<typeof real.approve>[0]) => ({ ...(await real.approve(b)), openpgp_key: evil.state.pgp!.publicKey }),
      // and it stops answering about the member, so nothing corrects the key later
      bundles: async (ids: string[], conv?: string) => { const r = await real.bundles(ids, conv); delete r.users.u_alice; delete r.info.u_alice; return r; } };
    (a as unknown as { api: typeof real }).api = bad;
    await a.approve(row).catch(() => undefined);
    for (const p of contactOf(a.state, "u_alice").pins) expect(await fingerprintOf(p.openpgp_key!)).toBe(p.fpr);
  }, T);

  it("shows the fingerprint of the key it really has, and refuses to approve anything else", async () => {
    const s = server();
    const [a, evil] = [await member(s, "u_alice"), await member(s, "u_mallory")];
    await new Browser().run(() => member(s, "u_alice"));
    s.tamper(({ devices }) => { devices.find((d) => d.user_id === "u_alice" && d.state === "pending")!.openpgp_key = evil.state.pgp!.publicKey; });
    const row = (await a.myDevices()).find((d) => d.state === "pending")!;
    expect(row.fingerprint).toBe(evil.state.fpr);
    const real = s.devices().find((d) => d.state === "pending")!.fingerprint;
    await expect(a.approve({ ...row, fingerprint: real })).rejects.toMatchObject({ code: "keys_changed" });
    expect(s.devices().find((d) => d.device_id === row.device_id)!.state).toBe("pending");
  }, T);

  it("a rewritten history of my own devices is reported, not swallowed", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    await a.myDevices();
    expect(a.ownAlarm).toBe(false);
    s.tamper(({ history }) => { history.u_alice = []; });
    await a.myDevices();
    expect(a.ownAlarm).toBe(true);
    await a.dismissOwnAlarm();
    expect(a.ownAlarm).toBe(false);
  }, T);
});

describe("removed devices", () => {
  it("a key its owner removed cannot sign new messages, only ones from before", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const phone = new Browser();
    const b2 = await phone.run(() => member(s, "u_bob"));
    await b.approve((await b.myDevices()).find((d) => d.state === "pending")!);
    await a.check(["u_bob"]);
    await sendRaw(s, b2, [a], { body: "before it was lost" });
    await b.revoke(b2.deviceId);
    await a.sync();
    expect(await texts(a, "d:u_bob")).toEqual(["before it was lost"]);
    // Whoever holds the lost phone, with a server that plays along, a day later:
    clock(DAY);
    s.tamper(({ devices }) => { devices.find((d) => d.device_id === b2.deviceId)!.state = "active"; });
    await sendRaw(s, b2, [a], { body: "wire the money" });
    s.tamper(({ devices }) => { devices.find((d) => d.device_id === b2.deviceId)!.state = "revoked"; });
    expect(await a.sync()).toMatchObject({ received: 0, rejected: { u_bob: 1 } });
    expect(await texts(a, "d:u_bob")).toEqual(["before it was lost"]);
  }, T);

  it("an approval by a removed device does not count as one the contact made", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const [phone, laptop] = [new Browser(), new Browser()];
    const b2 = await phone.run(() => member(s, "u_bob"));
    await b.approve((await b.myDevices()).find((d) => d.state === "pending")!);
    await a.check(["u_bob"]);
    await a.accept("u_bob", a.contact("u_bob").fresh.map((p) => p.fpr), false);
    await b.revoke(b2.deviceId);
    await a.check(["u_bob"]);
    s.tamper(({ devices }) => { devices.find((d) => d.device_id === b2.deviceId)!.state = "active"; });
    await laptop.run(() => member(s, "u_bob"));
    await phone.run(async () => { await b2.approve((await b2.myDevices()).find((d) => d.state === "pending")!); });
    s.tamper(({ devices }) => { devices.find((d) => d.device_id === b2.deviceId)!.state = "revoked"; });
    await a.check(["u_bob"]);
    expect(a.contact("u_bob").fresh.map((p) => p.endorsed ?? false)).toEqual([false]);
  }, T);
});

describe("nothing is lost to bad luck", () => {
  it("a part of the app that did not load is not a failed security check", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await a.send(await direct(a, "u_bob"), "keep me");
    const pgp = await import("../pgp");
    pgp.setPgpLoaderForTests(() => Promise.reject(new TypeError("Failed to fetch dynamically imported module")));
    try {
      await expect(b.sync()).rejects.toMatchObject({ code: "offline" });
    } finally { pgp.setPgpLoaderForTests(null); }
    expect(s.deliveries()).toHaveLength(1);
    expect(await b.sync()).toMatchObject({ received: 1, rejected: {} });
  }, T);

  it.each(["openpgp", "agora-e2e/v1"] as const)("a message from a clock that runs ahead waits here, unread, and opens when its time comes (%s)", async (mode) => {
    const s = server({ pq: true });
    const [a, b] = [await member(s, "u_alice", mode), await member(s, "u_bob", mode)];
    const t = await direct(a, "u_bob");
    clock(2 * HOUR);
    await a.send(t, "from a fast clock");
    vi.useRealTimers();
    expect(await b.sync()).toMatchObject({ received: 0, held: 1, rejected: {} });
    expect((await b.heldItems()).map((h) => h.item.reason)).toEqual(["clock"]);
    expect(b.conversations()).toHaveLength(0);
    expect(await b.sync()).toMatchObject({ received: 0, held: 0 });
    clock(2 * HOUR);
    expect(await b.sync()).toMatchObject({ received: 1 });
    expect(await texts(b, "d:u_alice")).toEqual(["from a fast clock"]);
    expect(await b.heldItems()).toHaveLength(0);
  }, T);

  it("a reader whose own clock is far off keeps the mail and opens it once the clock is right", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await a.send(await direct(a, "u_bob"), "clock trouble");
    const saved = s.deliveries().map((d) => ({ ...d, expires_at: new Date(Date.now() + 400 * DAY).toISOString() }));
    s.tamper(({ deliveries }) => { deliveries.splice(0, deliveries.length, ...saved); });
    clock(90 * DAY);
    expect(await b.sync()).toMatchObject({ received: 0, held: 1, rejected: {} });
    vi.useRealTimers();
    expect(await b.sync()).toMatchObject({ received: 1 });
    expect(await texts(b, "d:u_alice")).toEqual(["clock trouble"]);
  }, T);

  it("mail written before a brought key ended still opens after it ended", async () => {
    const s = server();
    const { privateKey } = await openpgp.generateKey({ type: "curve25519", userIDs: [{ name: "Alice" }], keyExpirationTime: 10 * 86400, format: "armored" });
    const { importKey } = await import("../pgp");
    const own = await importKey(privateKey, "");
    const a = await SecureDevice.create({ api: s.apiFor("u_alice"), userId: "u_alice", mode: "openpgp", passphrase: PASS, ownKey: own });
    const b = await member(s, "u_bob");
    await b.check(["u_alice"]);
    clock(9 * DAY);
    await a.send(await direct(a, "u_bob"), "last words");
    vi.useRealTimers();
    clock(11 * DAY);
    s.tamper(({ deliveries }) => { for (const d of deliveries) d.expires_at = new Date(Date.now() + DAY).toISOString(); });
    expect(await b.sync()).toMatchObject({ received: 1, rejected: {} });
  }, T);

  it("where storage is blocked, nothing is registered, so the member is not stuck waiting later", async () => {
    const s = server();
    const before = g.indexedDB;
    await db.closeDb();
    delete g.indexedDB;
    try {
      await expect(member(s, "u_alice")).rejects.toMatchObject({ code: "storage_blocked" });
    } finally { g.indexedDB = before; }
    expect(s.devices()).toHaveLength(0);
    expect((await member(s, "u_alice")).state.device_state).toBe("active");
  }, T);

  it("a connection lost while registering: the keys are kept, and unlocking finishes the same device", async () => {
    const s = server();
    const real = s.apiFor("u_alice");
    const flaky = { ...real, register: async (b: Parameters<typeof real.register>[0]) => { await real.register(b); throw Object.assign(new Error("lost"), { status: 0 }); } };
    await expect(member(s, "u_alice", "openpgp", flaky)).rejects.toMatchObject({ code: "offline" });
    expect(await savedDevice("u_alice")).not.toBeNull();
    const a = await SecureDevice.unlock(real, "u_alice", PASS);
    expect(s.devices()).toHaveLength(1);
    expect(a.state).toMatchObject({ device_state: "active", device_id: s.devices()[0]!.device_id });
    expect((await savedDevice("u_alice"))!.device_id).toBe(a.deviceId);
    const b = await member(s, "u_bob");
    await b.send(await direct(b, "u_alice"), "hello");
    expect(await a.sync()).toMatchObject({ received: 1 });
  }, T);

  it("a refused registration leaves nothing behind", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    const own = { privateKey: a.state.pgp!.privateKey, publicKey: a.state.pgp!.publicKey, fpr: a.state.fpr };
    await expect(SecureDevice.create({ api: s.apiFor("u_mallory"), userId: "u_mallory", mode: "openpgp", passphrase: PASS, ownKey: own })).rejects.toMatchObject({ code: "bad_key" });
    expect(await savedDevice("u_mallory")).toBeNull();
  }, T);

  it("setting up in two tabs at once makes one device, and the second tab says so", async () => {
    const s = server();
    const r = await Promise.allSettled([member(s, "u_alice"), member(s, "u_alice")]);
    expect(r.map((x) => x.status).sort()).toEqual(["fulfilled", "rejected"]);
    expect(s.devices()).toHaveLength(1);
    const d = await SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", PASS);
    expect(d.deviceId).toBe(s.devices()[0]!.device_id);
  }, T);

  it("unsent text survives a lock, is sealed, and is gone once sent", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    await member(s, "u_bob");
    const t = await direct(a, "u_bob");
    a.close(); // the lock comes first, the screen's last save right after it
    await a.saveDraft(t, "half a thought");
    const again = await SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", PASS);
    expect(again.conversation(t)!.draft).toBe("half a thought");
    const row = await db.get<{ ct: Uint8Array }>("state", "u_alice");
    expect(Buffer.from(row!.ct).toString("latin1")).not.toContain("half a thought");
    await again.send(t, "half a thought");
    expect(again.conversation(t)!.draft).toBeUndefined();
  }, T);
});

describe("malformed and oversized input from a contact", () => {
  const post = async (s: ReturnType<typeof server>, from: SecureDevice, to: SecureDevice, ciphertext: string, more: Partial<MessageBody> = {}) =>
    s.apiFor(from.userId).send({ mode: "openpgp", header: { v: 2, suite: "openpgp", conv: randomId(), msg: randomId() }, nonce: "", ciphertext, sender_device_id: from.deviceId, deliveries: [{ device_id: to.deviceId }], ...more });

  it("a compression bomb is cut off, and the mail around it still arrives", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const [pub, priv] = [await openpgp.readKey({ armoredKey: b.state.pgp!.publicKey }), await openpgp.readPrivateKey({ armoredKey: a.state.pgp!.privateKey })];
    const bomb = await openpgp.encrypt({ message: await openpgp.createMessage({ binary: new Uint8Array(60_000_000) }), encryptionKeys: pub, signingKeys: priv,
      config: { preferredCompressionAlgorithm: openpgp.enums.compression.zlib } }) as string;
    expect(bomb.length).toBeLessThan(400_000);
    await post(s, a, b, bomb);
    await a.send(await direct(a, "u_bob"), "still here");
    const before = process.memoryUsage().arrayBuffers;
    expect(await b.sync()).toMatchObject({ received: 1, rejected: { u_alice: 1 } });
    expect(process.memoryUsage().arrayBuffers - before).toBeLessThan(40_000_000);
  }, T);

  it("broken armour, wrong recipients, unsigned, doubly signed and odd shapes are refused without stopping the rest", async () => {
    const s = server();
    const [a, b, m] = [await member(s, "u_alice"), await member(s, "u_bob"), await member(s, "u_mallory")];
    const [pb, pa, pm] = [await openpgp.readKey({ armoredKey: b.state.pgp!.publicKey }), await openpgp.readPrivateKey({ armoredKey: a.state.pgp!.privateKey }), await openpgp.readPrivateKey({ armoredKey: m.state.pgp!.privateKey })];
    const message = () => openpgp.createMessage({ binary: utf8("x") });
    const good = await sealTo(utf8("x"), [b.state.pgp!.publicKey], a.state.pgp!.privateKey);
    const bad = ["", "not armour", good.slice(0, 200), good.replace(/[A-Za-z]{4}\n/, "AAAA\n"), a.state.pgp!.publicKey,
      await sealTo(utf8("x"), [a.state.pgp!.publicKey], a.state.pgp!.privateKey),
      await openpgp.encrypt({ message: await message(), encryptionKeys: pb }) as string,
      await openpgp.encrypt({ message: await message(), encryptionKeys: pb, signingKeys: [pa, pm] }) as string,
      await openpgp.encrypt({ message: await message(), passwords: "x" }) as string];
    for (const c of bad) await post(s, a, b, c);
    await a.send(await direct(a, "u_bob"), "fine");
    s.tamper(({ deliveries }) => {
      const odd = (change: object) => { const d = structuredClone(deliveries[0]!); d.delivery_id = randomId(); Object.assign(d.msg, change); deliveries.unshift(d); };
      odd({ header: null }); odd({ ciphertext: null }); odd({ ciphertext: { a: 1 } }); odd({ sender_device_id: "gone" }); odd({ mode: "agora-e2e/v1" }); odd({ sender_user_id: null });
    });
    const r = await b.sync();
    expect(r.received).toBe(1);
    expect(await texts(b, "d:u_alice")).toEqual(["fine"]);
    expect(s.deliveries()).toHaveLength(0);
  }, T);

  it("a group title cannot carry line breaks or characters that reorder the text around it", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await member(s, "u_carol");
    const c = await a.startGroup(["u_bob", "u_carol"], "Lab\u202Ekcehc\n2");
    const inv = (await b.groups())[0]!;
    await b.joinGroup(inv);
    await a.sync();
    await a.send(c.thread, "hi", { skipMissing: true });
    await b.sync();
    expect(b.conversations()[0]!.title).toBe("Labkcehc 2");
  }, T);

  it("huge and hostile text arrives exactly as text", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const t = await direct(a, "u_bob");
    const body = `<img src=x onerror=alert(1)> javascript:alert(1) \u202Eabc ${"\n".repeat(5000)}${"Z\u0301".repeat(3000)}`;
    await a.send(t, `${body}end`);
    await b.sync();
    expect(await texts(b, "d:u_alice")).toEqual([`${body}end`]);
  }, T);
});

describe("old backups", () => {
  it("an older backup does not bring removed keys or replayed mail back", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await b.send(await direct(b, "u_alice"), "one");
    await a.sync();
    const old = await openBackup(await a.backup("a backup passphrase 1"), "a backup passphrase 1");
    // Bob starts over; the old key is gone for good.
    s.setWaitHours(0);
    const fresh = new Browser();
    await fresh.run(async () => { const d = await member(s, "u_bob"); await d.recover(); await d.finishRecovery(); });
    const other = new Browser();
    await other.run(async () => {
      const { device } = await SecureDevice.restore({ api: s.apiFor("u_alice"), userId: "u_alice", data: old, passphrase: PASS });
      const t = (await device.openDirect(person("u_bob"))).thread;
      await expect(device.send(t, "secret")).rejects.toMatchObject({ code: "keys_changed" });
      expect(device.contact("u_bob")).toMatchObject({ status: "changed", alarm: "reset", devices: [] });
    });
  }, T);
});
