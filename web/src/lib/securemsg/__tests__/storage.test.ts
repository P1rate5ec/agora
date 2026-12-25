// @vitest-environment node
import { Browser, PASS, direct, member, server, texts } from "./helpers";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SecureDevice } from "../client";
import { openBackup } from "../backup";
import { savedDevice } from "../enroll";
import { closeDb, get, getAll, ownerRange, tx } from "../db";
import { KDF_COST, kdfOk, newKdf, passphraseKey, setKdfCostForTests, strengthOf, suggestPassphrase } from "../kdf";
import { moveOldRecord, oldRecord, writeOldRecord } from "../localStore";
import { makeKey } from "../pgp";
import { Vault, purgeExpired, readHeader } from "../vault";

const T = 60_000;
const NEW = "another long passphrase";
afterEach(() => { vi.restoreAllMocks(); });

describe("two tabs", () => {
  it("neither tab overwrites the other's messages, and each sees the other's changes", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const b2 = await SecureDevice.unlock(s.apiFor("u_bob"), "u_bob", PASS);
    const t = await direct(a, "u_bob");
    await a.send(t, "important");
    await b.sync();
    await b2.setIdleMinutes(5); // the second tab saves from its older copy
    await a.send(t, "second");
    await Promise.all([b.sync(), b2.sync()]);
    expect(s.deliveries()).toHaveLength(0);
    for (const d of [b, b2, await SecureDevice.unlock(s.apiFor("u_bob"), "u_bob", PASS)]) {
      expect(await texts(d, "d:u_alice")).toEqual(["important", "second"]);
      expect(d.state.prefs.idle_minutes).toBe(5);
    }
  }, T);

  it("many changes at once from both tabs all survive", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    const a2 = await SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", PASS);
    await Promise.all(Array.from({ length: 12 }, (_, i) => direct(i % 2 ? a : a2, `u_${i}`)));
    await a.vault.refresh();
    expect(a.conversations()).toHaveLength(12);
  }, T);

  it("removing the device in one tab locks the other", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    const gone = vi.fn();
    a.onGone = gone;
    await Vault.erase("u_alice");
    expect(gone).toHaveBeenCalledWith("erased");
    expect(await savedDevice("u_alice")).toBeNull();
    await expect(a.setIdleMinutes(5)).rejects.toMatchObject({ code: "locked" });
    expect(await getAll("msgs", ownerRange("u_alice"))).toEqual([]);
  }, T);
});

describe("room and paging", () => {
  it("hundreds of long messages arrive in pages and load a page at a time", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const t = await direct(a, "u_bob");
    for (let i = 0; i < 70; i++) await a.send(t, `${i} ${"A".repeat(i % 10 ? 10 : 90_000)}`);
    expect((await b.sync()).received).toBe(70);
    expect(s.deliveries()).toHaveLength(0);
    const last = await b.messages("d:u_alice", 30);
    expect(last.more).toBe(true);
    expect(last.items.map((m) => parseInt(m.body))).toEqual(Array.from({ length: 30 }, (_, i) => 40 + i));
    const older = await b.messages("d:u_alice", 50, last.items[0]!.seq);
    expect(older).toMatchObject({ more: false });
    expect(older.items).toHaveLength(40);
  }, T * 2);

  it("a full disk is explained, nothing is acknowledged, and it works again once there is room", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await a.send(await direct(a, "u_bob"), "wait for me");
    await b.check(["u_alice"]);
    const real = IDBObjectStore.prototype.put;
    const put = vi.spyOn(IDBObjectStore.prototype, "put").mockImplementation(function (this: IDBObjectStore, v: unknown, k?: IDBValidKey) {
      if (this.name === "msgs") throw new DOMException("full", "QuotaExceededError");
      return real.call(this, v, k);
    });
    await expect(b.sync()).rejects.toMatchObject({ code: "storage_full", message: expect.stringMatching(/no room left/) as string });
    expect(s.deliveries()).toHaveLength(1);
    put.mockRestore();
    expect((await b.sync()).received).toBe(1);
  }, T);

  it("one damaged record does not hide the others", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    await member(s, "u_bob");
    const t = await direct(a, "u_bob");
    for (const x of ["one", "two", "three"]) await a.send(t, x);
    const rows = await getAll<{ id: string; ct: Uint8Array; seq: number }>("msgs", ownerRange("u_alice"));
    const two = rows.sort((x, y) => x.seq - y.seq)[1]!;
    two.ct[5]! ^= 1;
    await tx(["msgs"], "readwrite", (o) => { o("msgs").put(two); });
    expect(await texts(a, t)).toEqual(["one", "three"]);
  }, T);
});

describe("passphrase", () => {
  it("uses Argon2id with memory-hard settings; the record says how, never what", async () => {
    expect(KDF_COST).toEqual({ m: 65536, t: 3, p: 1 });
    await member(server(), "u_alice");
    const h = (await readHeader("u_alice"))!;
    expect(h.kdf.name).toBe("argon2id");
    expect(JSON.stringify(h)).not.toContain(PASS);
    expect(kdfOk({ ...h.kdf, m: 8_000_000 })).toBe(false); // a crafted file cannot freeze the browser
    setKdfCostForTests(null);
    const k = newKdf();
    setKdfCostForTests({ m: 32, t: 1, p: 1 });
    const start = performance.now();
    await passphraseKey(PASS, k);
    expect(performance.now() - start).toBeGreaterThan(100);
  }, T);
  it("can be changed; the old one stops working and messages stay", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    await member(s, "u_bob");
    const t = await direct(a, "u_bob");
    await a.send(t, "kept");
    await expect(a.changePassphrase("wrong wrong wrong", NEW)).rejects.toThrow(/not right/);
    await a.changePassphrase(PASS, NEW);
    await expect(SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", PASS)).rejects.toThrow(/not right/);
    expect(await texts(await SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", NEW), t)).toEqual(["kept"]);
  }, T);
  it("rates and suggests passphrases", () => {
    expect(["short", "aaaaaaaaaaaaaaa", "password12345", "correct horse battery", "correct horse battery staple cat", "oops, the soil sample dried out"].map(strengthOf)).toEqual(["short", "weak", "weak", "fair", "strong", "strong"]);
    expect(suggestPassphrase()).toMatch(/^([a-hjkmnp-z2-9]{4}-){5}[a-hjkmnp-z2-9]{4}$/);
    for (let i = 0; i < 400; i++) expect(strengthOf(suggestPassphrase())).toBe("strong"); // also one that starts with a double letter
  });
});

describe("disappearing messages", () => {
  it("are erased on time while the device is locked, and seen-marks outlive them", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await a.send(await direct(a, "u_bob"), "brief", { ttl: 3600 });
    const saved = structuredClone(s.deliveries()[0]!);
    await b.sync();
    b.close(); a.close();
    await purgeExpired(Date.now() + 3601_000);
    expect(await getAll("msgs", ownerRange("u_bob"))).toEqual([]);
    const again = await SecureDevice.unlock(s.apiFor("u_bob"), "u_bob", PASS);
    s.deliveries().push(saved);
    expect((await again.sync()).received).toBe(0);
  }, T);
});

describe("backup and restore", () => {
  it("brings back the same device with messages, contacts and verification; waiting mail still arrives", async () => {
    const s = server();
    const home = new Browser();
    const b = await member(s, "u_bob");
    const { file, number } = await home.run(async () => {
      const a = await member(s, "u_alice");
      const t = await direct(a, "u_bob");
      await a.send(t, "history");
      await a.send(t, "brief", { ttl: 3600 });
      await a.verify("u_bob", a.contact("u_bob").devices.map((d) => d.fpr));
      return { file: await a.backup(NEW), number: a.contact("u_bob").safety_number };
    });
    expect(file).not.toMatch(/history|PRIVATE|u_bob/);
    await b.sync();
    const saved = structuredClone(s.deliveries());
    expect(saved).toEqual([]);
    await b.send("d:u_alice", "sent while your laptop was lost");
    await expect(openBackup(file, "not that passphrase")).rejects.toThrow(/not this backup's passphrase/);
    await expect(openBackup("{}", NEW)).rejects.toThrow(/not an Agora/);
    await new Browser().run(async () => {
      const { device, newKey } = await SecureDevice.restore({ api: s.apiFor("u_alice"), userId: "u_alice", data: await openBackup(file, NEW), passphrase: PASS });
      expect(newKey).toBe(false);
      expect(await texts(device, "d:u_bob")).toEqual(["history"]); // disappearing messages are not in backups
      expect(device.contact("u_bob")).toMatchObject({ status: "verified", safety_number: number });
      expect((await device.sync()).received).toBe(1);
    });
    expect(s.devices().filter((d) => d.user_id === "u_alice")).toHaveLength(1);
    await b.check(["u_alice"]);
    expect(b.contact("u_alice").status).toBe("unverified"); // nothing changed for Bob
  }, T);

  it("after the key was removed, messages come back under a new key that needs approval", async () => {
    const s = server();
    await member(s, "u_bob");
    const file = await new Browser().run(async () => {
      const a = await member(s, "u_alice");
      await a.send(await direct(a, "u_bob"), "history");
      const f = await a.backup(NEW);
      await a.revoke(a.deviceId);
      return f;
    });
    await new Browser().run(async () => {
      const { device, newKey } = await SecureDevice.restore({ api: s.apiFor("u_alice"), userId: "u_alice", data: await openBackup(file, NEW), passphrase: PASS });
      expect(newKey).toBe(true);
      expect(device.state.device_state).toBe("pending");
      expect(await texts(device, "d:u_bob")).toEqual(["history"]);
    });
  }, T);

  it("refuses another account's backup", async () => {
    const s = server();
    const file = await (await member(s, "u_alice")).backup(NEW);
    await expect(SecureDevice.restore({ api: s.apiFor("u_bob"), userId: "u_bob", data: await openBackup(file, NEW), passphrase: PASS })).rejects.toThrow(/another Agora account/);
  }, T);
});

describe("the first version's record", () => {
  it("moves keys and messages over once, then removes the old record; earlier verification asks again", async () => {
    const s = server();
    const m = new Map<string, string>();
    const store = { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
    const key = await makeKey();
    await writeOldRecord({ mode: "openpgp", user_id: "u_alice", device_id: "dev_old", pgp: key, messages: [
      { id: "m1", conv: "conv-one", from_user: "u_bob", body: "old words", sent: 1_790_000_000_000, outgoing: false, expires_at: null },
      { id: "m2", conv: "conv-one", from_user: "u_bob", body: "poison", sent: 1e300, outgoing: false, expires_at: null }],
      conversations: { "conv-one": { conv: "conv-one", participants: ["u_bob"], updated: 5 } }, verified: { u_bob: "12345" } }, PASS, 1000, store);
    expect(oldRecord("u_alice", store)).not.toBeNull();
    await expect(moveOldRecord(s.apiFor("u_alice"), "u_alice", "wrong wrong wrong", store)).rejects.toThrow(/not right/);
    const { vault } = await moveOldRecord(s.apiFor("u_alice"), "u_alice", PASS, store);
    const a = new SecureDevice(s.apiFor("u_alice"), vault);
    expect(a.state.fpr).toBe(key.fpr);
    expect(await texts(a, "d:u_bob")).toEqual(["old words"]);
    expect(oldRecord("u_alice", store)).toBeNull();
    await member(s, "u_bob");
    await a.check(["u_bob"]);
    expect(a.contact("u_bob")).toMatchObject({ status: "changed", was_verified: true });
  }, T);
});

it("the database survives being closed under it", async () => {
  await member(server(), "u_alice");
  await closeDb();
  expect(await get("state", "u_alice")).toBeTruthy();
}, T);
