// @vitest-environment node
import { NAMES, PASS, direct, member, sendRaw, server, texts } from "./helpers";
import { describe, expect, it } from "vitest";
import * as openpgp from "openpgp";
import { SecureDevice, PREKEY_ROTATE_MS } from "../client";
import { randomId, utf8 } from "../base";
import { padBytes } from "../envelope";
import { pgpSafetyNumber } from "../safety";
import { get } from "../db";

const T = 60_000;

describe.each(["openpgp", "agora-e2e/v1"] as const)("secure messages round trip (%s)", (mode) => {
  const setUp = async () => {
    const s = server({ pq: mode !== "openpgp" });
    return { s, alice: await member(s, "u_alice", mode), bob: await member(s, "u_bob", mode) };
  };

  it("two devices exchange messages; the server only ever holds ciphertext and public keys", async () => {
    const { s, alice, bob } = await setUp();
    const t = await direct(alice, "u_bob");
    const sent = await alice.send(t, "draft theorem 4, page 14");
    expect(sent).toMatchObject({ status: "sent" });
    expect(sent.server_expires_at).toBeTruthy();
    const wire = JSON.stringify(s.deliveries()) + JSON.stringify(s.devices());
    expect(wire).not.toContain("theorem");
    expect(wire).not.toMatch(/PRIVATE KEY|seed/);
    expect(await bob.sync()).toMatchObject({ received: 1, held: 0, rejected: {} });
    expect(s.deliveries()).toHaveLength(0);
    const back = bob.conversations()[0]!;
    expect(back).toMatchObject({ thread: "d:u_alice", members: ["u_alice"], unread: 1 });
    expect(bob.name("u_alice")).toBe(NAMES.u_alice);
    await bob.send(back.thread, "looks right");
    await alice.sync();
    expect(await texts(alice, t)).toEqual(["draft theorem 4, page 14", "looks right"]);
    alice.close();
    await expect(SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", "not the passphrase")).rejects.toThrow(/passphrase is not right/);
    const again = await SecureDevice.unlock(s.apiFor("u_alice"), "u_alice", PASS);
    expect(await texts(again, t)).toEqual(["draft theorem 4, page 14", "looks right"]);
  }, T);

  it("shows the same safety number on both sides, and verified only after comparing", async () => {
    const { alice, bob } = await setUp();
    await alice.check(["u_bob"]);
    await bob.check(["u_alice"]);
    const a = alice.contact("u_bob");
    expect(a.safety_number).toMatch(/^(\d{5} ){11}\d{5}$/);
    expect(a.safety_number).toBe(bob.contact("u_alice").safety_number);
    expect(a.status).toBe("unverified");
    await alice.verify("u_bob", a.devices.map((d) => d.fpr));
    expect(alice.contact("u_bob").status).toBe("verified");
  }, T);

  it("a message the server relabels as someone else's never shows", async () => {
    const { s, alice, bob } = await setUp();
    const mallory = await member(s, "u_mallory", mode);
    await bob.check(["u_alice", "u_mallory"]);
    await mallory.send(await direct(mallory, "u_bob"), "hi from alice, honest");
    s.tamper(({ deliveries, devices }) => {
      const m = deliveries[0]!.msg;
      m.sender_user_id = "u_alice";
      m.sender_device_id = devices.find((d) => d.user_id === "u_alice")!.device_id;
    });
    expect(await bob.sync()).toMatchObject({ received: 0, rejected: { u_alice: 1 } });
    expect(bob.conversations()).toHaveLength(0);
    void alice;
  }, T);

  it("disappearing messages end on both devices, also while locked", async () => {
    const { alice, bob } = await setUp();
    const t = await direct(alice, "u_bob");
    await alice.send(t, "self-destructs", { ttl: 3600 });
    await bob.sync();
    const m = (await bob.messages("d:u_alice")).items[0]!;
    expect(m.expires_at! - m.sent).toBe(3600_000);
    bob.close();
    expect(await alice.purge(Date.now() + 3601_000)).toBe(2); // both members' copies live in this one test browser
    expect(await texts(alice, t)).toEqual([]);
    expect(alice.conversations(Date.now() + 3601_000)[0]!.preview).toBeNull();
  }, T);
});

describe("what a hostile server or sender cannot do", () => {
  it("the same message never shows twice, whatever ids it is given, and not in another conversation", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const t = await direct(a, "u_bob");
    await a.send(t, "approve transfer");
    const saved = structuredClone(s.deliveries()[0]!);
    await b.sync();
    for (const [msg, conv] of [["fresh-id-1", saved.msg.header], ["same", null], ["fresh-id-2", "other-conversation"]] as const) {
      const d = structuredClone(saved);
      const h = d.msg.header as Record<string, unknown>;
      if (msg !== "same") h.msg = msg;
      if (typeof conv === "string") h.conv = conv;
      s.deliveries().push(d);
      await b.sync();
      expect(s.deliveries()).toHaveLength(0);
    }
    expect(await texts(b, "d:u_alice")).toEqual(["approve transfer"]);
    // Still true after the member deletes the conversation.
    await b.clear("d:u_alice");
    s.deliveries().push(structuredClone(saved));
    expect((await b.sync()).received).toBe(0);
    expect(b.conversations()).toHaveLength(0);
  }, T);

  it("someone else's words cannot be passed off as one's own", async () => {
    const s = server();
    const [a, b, m] = [await member(s, "u_alice"), await member(s, "u_bob"), await member(s, "u_mallory")];
    await a.send(await direct(a, "u_bob"), "my unpublished idea");
    const item = structuredClone(s.deliveries()[0]!);
    await b.sync();
    // Even if the directory listed Alice's public key as Mallory's.
    s.tamper(({ devices }) => { devices.find((d) => d.user_id === "u_mallory")!.openpgp_key = a.state.pgp!.publicKey; });
    s.deliveries().push({ ...item, delivery_id: "again", msg: { ...item.msg, sender_user_id: "u_mallory", sender_device_id: m.deviceId, header: { v: 2, suite: "openpgp", conv: "mallory-conv", msg: "mallory-msg" } } });
    expect(await b.sync()).toMatchObject({ received: 0 });
    expect(b.conversations().map((c) => c.thread)).toEqual(["d:u_alice"]);
    expect(await texts(b, "d:u_alice")).toEqual(["my unpublished idea"]);
  }, T);

  it("signed text that is not an Agora message is never shown", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    await sendRaw(s, a, [b], { raw: utf8("I quit.") });
    await sendRaw(s, a, [b], { raw: padBytes(utf8("I quit.")) });
    await sendRaw(s, a, [b], { raw: padBytes(utf8('{"t":"agora-msg/1","body":"x","to":["u_alice","u_bob"],"sent":1,"expires_at":null}')) });
    expect(await b.sync()).toMatchObject({ received: 0, rejected: { u_alice: 3 } });
    expect(b.conversations()).toHaveLength(0);
    expect(s.deliveries()).toHaveLength(0);
  }, T);

  it("absurd values from a contact are refused and leave the conversation working", async () => {
    const s = server();
    const [a, b] = [await member(s, "u_alice"), await member(s, "u_bob")];
    const t = await direct(a, "u_bob");
    const day = 86_400_000;
    await a.send(t, "fine");
    const env = (sent: string) => padBytes(utf8(`{"body":"x","conv":"${"c".repeat(22)}","expires_at":null,"from":{"device":"${a.deviceId}","fpr":"${a.state.fpr}","user":"u_alice"},"group":null,"msg":"${"m".repeat(22)}","sent":${sent},"t":"agora-pgp/v2","to":[{"device":"${b.deviceId}","fpr":"${b.state.fpr}","user":"u_bob"}],"v":2}`));
    for (const sent of ["1e300", "-1", "1.5", "null", '"now"']) await sendRaw(s, a, [b], { raw: env(sent) });
    await sendRaw(s, a, [b], { sent: Date.now() + day });
    await sendRaw(s, a, [b], { sent: Date.now() - 40 * day });
    // The one dated tomorrow may be a fast clock: it is kept aside, still locked, and not shown.
    expect(await b.sync()).toMatchObject({ received: 1, held: 1, rejected: { u_alice: 6 } });
    expect((await b.heldItems()).map((h) => h.item.reason)).toEqual(["clock"]);
    expect(await texts(b, "d:u_alice")).toEqual(["fine"]);
  }, T);

  it("a third person cannot write into a conversation of two", async () => {
    const s = server();
    const [a, b, m] = [await member(s, "u_alice"), await member(s, "u_bob"), await member(s, "u_mallory")];
    const t = await direct(a, "u_bob");
    await a.send(t, "hi bob");
    await b.sync();
    await b.check(["u_mallory"]);
    await sendRaw(s, m, [b], { conv: a.conversation(t)!.conv, body: "injected" });
    expect(await b.sync()).toMatchObject({ received: 0, rejected: { u_mallory: 1 } });
    expect(await texts(b, "d:u_alice")).toEqual(["hi bob"]);
  }, T);

  it("a message that lists other people without being a group message is refused", async () => {
    const s = server();
    const [a, b, m] = [await member(s, "u_alice"), await member(s, "u_bob"), await member(s, "u_mallory")];
    const to = [b, m].map((d) => ({ user: d.userId, device: d.deviceId, fpr: d.state.fpr })).sort((x, y) => (x.device < y.device ? -1 : 1));
    const body = JSON.stringify({ body: "x", conv: randomId(), expires_at: null, from: { device: a.deviceId, fpr: a.state.fpr, user: "u_alice" }, group: null, msg: randomId(), sent: Date.now(), t: "agora-pgp/v2",
      to: to.map((x) => ({ device: x.device, fpr: x.fpr, user: x.user })), v: 2 });
    await sendRaw(s, a, [b], { raw: padBytes(utf8(body)) });
    expect(await b.sync()).toMatchObject({ received: 0, rejected: { u_alice: 1 } });
  }, T);
});

describe("sending", () => {
  it("keeps the message and sends exactly the same one again after a lost connection", async () => {
    const s = server();
    const real = s.apiFor("u_alice");
    let drop = true;
    const a = await member(s, "u_alice", "openpgp", { ...real, send: async (b) => { const r = await real.send(b); if (drop) { drop = false; throw Object.assign(new Error("lost"), { status: 0 }); } return r; } });
    const b = await member(s, "u_bob");
    const t = await direct(a, "u_bob");
    const m = await a.send(t, "only once");
    expect(m).toMatchObject({ status: "failed", error: expect.stringMatching(/connection/) as string });
    const kept = (await a.messages(t)).items[0]!;
    expect(await a.retry(kept)).toMatchObject({ status: "sent", id: m.id });
    expect((await a.messages(t)).items).toHaveLength(1);
    expect((await b.sync()).received).toBe(1);
    expect(await texts(b, "d:u_alice")).toEqual(["only once"]);
  }, T);

  it("says plainly when the other person cannot be reached", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    const t = await direct(a, "u_bob");
    await expect(a.send(t, "hello")).rejects.toThrow(/Bob Example has not set up secure messages yet/);
    await expect(a.send(t, "   ")).rejects.toThrow(/Write a message/);
    await expect(a.send(t, "é".repeat(60_000))).rejects.toThrow(/too long/);
  }, T);

  it("length on the wire says only the size class", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    await member(s, "u_bob");
    const t = await direct(a, "u_bob");
    for (const n of [1, 2, 50, 51, 100]) await a.send(t, "x".repeat(n));
    expect(new Set(s.deliveries().map((d) => (d.msg.ciphertext as string).length)).size).toBe(1);
    const m = await openpgp.readMessage({ armoredMessage: s.deliveries()[0]!.msg.ciphertext as string });
    const data = m.packets.at(-1) as unknown as { version: number; aeadAlgorithm: number };
    expect([data.version, data.aeadAlgorithm]).toEqual([2, openpgp.enums.aead.ocb]);
  }, T);
});

describe("details", () => {
  it("refuses the post-quantum suite when the server has it off", async () => {
    await expect(member(server(), "u_alice", "agora-e2e/v1")).rejects.toThrow(/switched off/);
  });
  it("rotates the post-quantum prekey weekly, keeping identity keys", async () => {
    const s = server({ pq: true });
    const [a, b] = [await member(s, "u_alice", "agora-e2e/v1"), await member(s, "u_bob", "agora-e2e/v1")];
    await a.check(["u_bob"]);
    const before = a.contact("u_bob").safety_number;
    expect(await b.rotateIfDue()).toBe(false);
    expect(await b.rotateIfDue(Date.now() + PREKEY_ROTATE_MS + 1)).toBe(true);
    await a.send(await direct(a, "u_bob"), "after rotation");
    expect(a.contact("u_bob").safety_number).toBe(before);
    expect((await b.sync()).received).toBe(1);
  }, T);
  it("orders safety-number halves so both sides agree", () => {
    expect(pgpSafetyNumber("a", ["AA"], "b", ["BB"])).toBe(pgpSafetyNumber("b", ["BB"], "a", ["AA"]));
  });
  it("keeps nothing readable on disk", async () => {
    const s = server();
    const a = await member(s, "u_alice");
    await member(s, "u_bob");
    await a.send(await direct(a, "u_bob"), "draft theorem 4");
    const row = await get<{ ct: Uint8Array }>("state", "u_alice");
    const raw = Buffer.from(row!.ct).toString("latin1");
    expect(raw).not.toMatch(/PRIVATE|theorem|u_bob/);
  }, T);
});
