// @vitest-environment node
import { Browser, PASS, direct, member, server, texts } from "./helpers";
import { describe, expect, it } from "vitest";
import * as openpgp from "openpgp";
import type { SecureDevice } from "../client";
import { acceptOwn } from "../trust";
import type { VaultState } from "../types";

const T = 60_000;
const fprs = (d: SecureDevice, u: string) => d.contact(u).fresh.map((p) => p.fpr);
const swapKey = (s: ReturnType<typeof server>, victim: string, by: SecureDevice) => s.tamper(({ devices }) => {
  const d = devices.find((x) => x.user_id === victim && x.state === "active")!;
  d.openpgp_key = by.state.pgp!.publicKey;
  d.fingerprint = by.state.fpr;
});
async function trio() {
  const s = server();
  return { s, a: await member(s, "u_alice"), b: await member(s, "u_bob"), evil: await member(s, "u_mallory") };
}

describe("keys are pinned on first use", () => {
  it("a swapped key gets nothing and blocks sending, verified or not", async () => {
    for (const verified of [false, true]) await new Browser().run(async () => {
      const { s, a, evil } = await trio();
      const t = await direct(a, "u_bob");
      await a.send(t, "before");
      if (verified) await a.verify("u_bob", a.contact("u_bob").devices.map((d) => d.fpr));
      const waiting = s.deliveries().length;
      swapKey(s, "u_bob", evil);
      await expect(a.send(t, "secret")).rejects.toMatchObject({ code: "keys_changed" });
      expect(s.deliveries()).toHaveLength(waiting);
      expect(a.contact("u_bob")).toMatchObject({ status: "changed", was_verified: verified });
      expect(await texts(a, t)).toEqual(["before"]);
    });
  }, T);

  it("mail signed by a swapped key is kept aside unopened, not shown under the contact's name", async () => {
    const { s, a, b, evil } = await trio();
    await b.send(await direct(b, "u_alice"), "really bob");
    await a.sync();
    await evil.send(await direct(evil, "u_alice"), "forged from bob");
    swapKey(s, "u_bob", evil);
    s.tamper(({ deliveries, devices }) => {
      deliveries[0]!.msg.sender_user_id = "u_bob";
      deliveries[0]!.msg.sender_device_id = devices.find((d) => d.user_id === "u_bob")!.device_id;
    });
    expect(await a.sync()).toMatchObject({ received: 0, held: 1 });
    expect(await texts(a, "d:u_bob")).toEqual(["really bob"]);
    const held = await a.heldItems();
    expect(held).toHaveLength(1);
    expect(held[0]!.item).toMatchObject({ from_user: "u_bob", reason: "new_key" });
    // Even if the member accepts that key, words signed as someone else do not turn into Bob's.
    expect(await a.accept("u_bob", fprs(a, "u_bob"), false)).toEqual({ received: 0, rejected: 1 });
    expect(await texts(a, "d:u_bob")).toEqual(["really bob"]);
  }, T);

  it("a new device of a contact: held, accepted, then readable; refusing keeps the old devices working", async () => {
    const { s, a, b } = await trio();
    const phone = new Browser();
    const t = await direct(a, "u_bob");
    await a.send(t, "one");
    await b.sync();
    const b2 = await phone.run(() => member(s, "u_bob"));
    const pending = (await b.myDevices()).find((d) => d.state === "pending")!;
    await b.approve(pending);
    await phone.run(async () => {
      await b2.myDevices();
      await b2.send(await direct(b2, "u_alice"), "from my phone");
    });
    expect(await a.sync()).toMatchObject({ received: 0, held: 1 });
    const c = a.contact("u_bob");
    expect(c.status).toBe("changed");
    expect(c.fresh.map((p) => p.endorsed)).toEqual([true]); // Bob's first device signed for it, and that was checked here
    await expect(a.send(t, "two")).rejects.toThrow(/new or changed keys/);
    await a.refuse("u_bob", fprs(a, "u_bob"));
    expect(a.contact("u_bob").status).toBe("unverified");
    await a.send(t, "only to the first device");
    expect(s.deliveries().map((d) => d.device_id)).toEqual([b.deviceId]);
    await a.reconsider("u_bob");
    expect(await a.accept("u_bob", fprs(a, "u_bob"), false)).toEqual({ received: 1, rejected: 0 });
    expect(await texts(a, t)).toContain("from my phone");
    await a.send(t, "to both");
    expect(new Set(s.deliveries().slice(1).map((d) => d.device_id))).toEqual(new Set([b.deviceId, b2.deviceId]));
  }, T);

  it("a verified contact's new device needs a new comparison; accepting blindly is refused", async () => {
    const { s, a, b } = await trio();
    await a.check(["u_bob"]);
    await a.verify("u_bob", a.contact("u_bob").devices.map((d) => d.fpr));
    await new Browser().run(() => member(s, "u_bob"));
    await b.approve((await b.myDevices()).find((d) => d.state === "pending")!);
    await a.check(["u_bob"]);
    await expect(a.accept("u_bob", fprs(a, "u_bob"), false)).rejects.toThrow(/comparing/);
    // The number to compare already covers the new device, as Bob's own screen does.
    await b.check(["u_alice"]);
    expect(a.contact("u_bob").safety_number).toBe(b.contact("u_alice").safety_number);
    await a.accept("u_bob", fprs(a, "u_bob"), true);
    expect(a.contact("u_bob").status).toBe("verified");
  }, T);

  it("accepts only the keys that were on screen", async () => {
    const { s, a, evil } = await trio();
    await a.check(["u_bob"]);
    swapKey(s, "u_bob", evil);
    await a.check(["u_bob"]);
    await expect(a.accept("u_bob", ["SOMETHING ELSE"], false)).rejects.toMatchObject({ code: "keys_changed" });
    expect(a.contact("u_bob").status).toBe("changed");
  }, T);

  it("notices a rewritten history of someone's devices", async () => {
    const { s, a } = await trio();
    await a.check(["u_bob"]);
    s.tamper(({ history }) => { history.u_bob![0]!.at -= 5; history.u_bob![0]!.hash = "0".repeat(64); });
    await expect(a.send(await direct(a, "u_bob"), "x")).rejects.toMatchObject({ code: "keys_changed" });
    expect(a.contact("u_bob").alarm).toBe("history");
  }, T);

  it("does not trust a first key that the history does not account for", async () => {
    const { s, a, evil } = await trio();
    swapKey(s, "u_bob", evil);
    await expect(a.send(await direct(a, "u_bob"), "x")).rejects.toMatchObject({ code: "keys_changed" });
    expect(s.deliveries()).toHaveLength(0);
  }, T);

  it("starting over with new keys tells contacts, even though the old keys are gone", async () => {
    const { s, a, b } = await trio();
    const t = await direct(a, "u_bob");
    await a.send(t, "one");
    s.setWaitHours(0);
    await new Browser().run(async () => { const n = await member(s, "u_bob"); await n.recover(); await n.finishRecovery(); });
    await expect(a.send(t, "two")).rejects.toMatchObject({ code: "keys_changed" });
    expect(a.contact("u_bob")).toMatchObject({ alarm: "reset", devices: [] });
    await expect(b.sync()).rejects.toMatchObject({ code: "device_removed" });
    expect(b.state.device_state).toBe("removed");
  }, T);
});

describe("my own devices", () => {
  it("a device added to my account gets no copies until I approve it here", async () => {
    const { s, a, evil } = await trio();
    s.tamper(({ devices }) => { devices.push({ ...devices.find((d) => d.user_id === "u_mallory")!, device_id: "ghost", user_id: "u_alice" }); });
    void evil;
    const t = await direct(a, "u_bob");
    await a.send(t, "secret");
    expect(s.deliveries().some((d) => d.device_id === "ghost")).toBe(false);
    expect((await a.myDevices()).find((d) => d.device_id === "ghost")!.trust).toBe("new");
    expect(a.contact("u_bob").status).toBe("unverified"); // my own list does not block writing to others
  }, T);

  it("an approved second device gets copies of what I send, and asks me about the first", async () => {
    const { s, a } = await trio();
    const phone = new Browser();
    const a2 = await phone.run(() => member(s, "u_alice"));
    expect(a2.state.device_state).toBe("pending");
    await phone.run(() => expect(a2.sync()).rejects.toMatchObject({ code: "device_pending" }));
    await a.approve((await a.myDevices()).find((d) => d.state === "pending")!);
    const t = await direct(a, "u_bob");
    await a.send(t, "seen on both");
    await phone.run(async () => {
      expect((await a2.myDevices()).map((d) => d.trust).sort()).toEqual(["new", "this"]);
      expect(await a2.sync()).toMatchObject({ received: 0, held: 1 });
      await a2.accept("u_alice", fprs(a2, "u_alice"), false);
      const got = (await a2.messages("d:u_bob")).items;
      expect(got).toMatchObject([{ body: "seen on both", outgoing: true }]);
    });
  }, T);

  it("removing a device stops copies to it", async () => {
    const { s, a } = await trio();
    await new Browser().run(() => member(s, "u_alice"));
    const second = (await a.myDevices()).find((d) => d.state === "pending")!;
    await a.approve(second);
    await a.revoke(second.device_id);
    await a.send(await direct(a, "u_bob"), "x");
    expect(s.deliveries().map((d) => d.user_id)).toEqual(["u_bob"]);
  }, T);
});

describe("messages are not lost when things change underway", () => {
  it("mail from a device its owner removed before I looked is still shown", async () => {
    const { a, b } = await trio();
    const t = await direct(a, "u_bob");
    await a.send(t, "first");
    await b.sync();
    await a.send(t, "second");
    await a.revoke(a.deviceId);
    expect(await b.sync()).toMatchObject({ received: 1, held: 0, rejected: {} });
    expect(await texts(b, "d:u_alice")).toEqual(["first", "second"]);
  }, T);

  it("mail from someone I never knew and can no longer look up is kept aside, not destroyed", async () => {
    const { s, a, b } = await trio();
    await a.send(await direct(a, "u_bob"), "hello from before");
    s.disconnect("u_alice", "u_bob");
    expect(await b.sync()).toMatchObject({ received: 0, held: 1 });
    const h = (await b.heldItems())[0]!.item;
    expect(h).toMatchObject({ reason: "unknown_sender", from_user: "u_alice" });
    expect(h.item.sender_device!.fingerprint).toBe(a.state.fpr);
    expect(await b.trustHeldSender("u_alice", a.state.fpr)).toEqual({ received: 1, rejected: 0 });
    expect(await texts(b, "d:u_alice")).toEqual(["hello from before"]);
    expect(await b.heldItems()).toEqual([]);
  }, T);

  it("nothing is acknowledged when the network fails halfway", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    const real = s.apiFor("u_bob");
    const lost = async (): Promise<never> => { throw Object.assign(new Error("down"), { status: 0 }); };
    let down = true;
    const b = await member(s, "u_bob", "openpgp", { ...real, bundles: (...x) => (down ? lost() : real.bundles(...x)) });
    await a.send(await direct(a, "u_bob"), "keep me");
    await expect(b.sync()).rejects.toThrow(/Check your connection/);
    expect(s.deliveries()).toHaveLength(1);
    down = false;
    expect((await b.sync()).received).toBe(1);
  }, T);
});

describe("one bad key never stops everyone", () => {
  it("skips an expired or damaged device and keeps the good ones", async () => {
    const { s, a, b } = await trio();
    const t = await direct(a, "u_bob");
    await a.send(t, "one");
    const old = await openpgp.generateKey({ type: "ecc", userIDs: [{ name: "Agora member" }], date: new Date(Date.now() - 864e6), keyExpirationTime: 86400, format: "armored" });
    s.tamper(({ devices }) => {
      const d = devices.find((x) => x.user_id === "u_bob")!;
      devices.push({ ...d, device_id: "expired", openpgp_key: old.publicKey }, { ...d, device_id: "junk", openpgp_key: "-----BEGIN PGP PUBLIC KEY BLOCK-----\n\njunk\n-----END PGP PUBLIC KEY BLOCK-----" });
    });
    await a.send(t, "two");
    expect(s.deliveries().map((d) => d.device_id)).toEqual([b.deviceId, b.deviceId]);
    void PASS;
  }, T);
});

describe("my own devices", () => {
  it("accepting one of two new devices leaves the other waiting", () => {
    const mk = (fpr: string) => ({ fpr, device_id: `dev_${fpr}`, suite: "openpgp" as const, openpgp_key: null, bundle: null, first_seen: 0, state: "new" as const });
    const st = { user_id: "u_me", contacts: { u_me: { name: null, pins: [mk("a1"), mk("b2")], hist: null, verified: null, alarm: "reset" } } } as unknown as VaultState;
    expect(acceptOwn(st, "a1")).toBe(true);
    expect(st.contacts.u_me!.pins.map((p) => p.state)).toEqual(["trusted", "new"]);
    expect(st.contacts.u_me!.alarm).toBe("reset");
    expect(acceptOwn(st, "zz")).toBe(false);
    expect(acceptOwn(st, "b2")).toBe(true);
    expect(st.contacts.u_me!.alarm).toBeNull();
  });
});
