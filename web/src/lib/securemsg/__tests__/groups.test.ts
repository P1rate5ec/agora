// @vitest-environment node
import { direct, member, server, sendRaw, texts } from "./helpers";
import { describe, expect, it } from "vitest";
import type { SecureDevice } from "../client";

const T = 60_000;
async function setUp(join = true) {
  const s = server();
  const [a, b, c] = [await member(s, "u_alice"), await member(s, "u_bob"), await member(s, "u_carol")];
  const g = await a.startGroup(["u_bob", "u_carol"], "Protein folding");
  if (join) for (const d of [b, c]) await d.joinGroup((await d.groups())[0]!);
  return { s, a, b, c, t: g.thread, conv: g.conv };
}
const joinAll = async (d: SecureDevice) => d.joinGroup((await d.groups()).find((g) => g.my_state === "invited")!);

describe("small groups", () => {
  it("everyone who joined reads and answers, and the name of the group travels inside the message", async () => {
    const { s, a, b, c, t } = await setUp();
    await a.send(t, "welcome");
    expect(JSON.stringify(s.groups()) + JSON.stringify(s.deliveries())).not.toContain("Protein");
    for (const d of [b, c]) {
      expect((await d.sync()).received).toBe(1);
      expect(d.conversation(t)).toMatchObject({ title: "Protein folding", members: expect.arrayContaining(["u_alice"]) as string[] });
    }
    await b.send(t, "thanks");
    await c.sync();
    expect(await texts(c, t)).toEqual(["welcome", "thanks"]);
  }, T);

  it("someone invited who has not joined gets nothing and is named; nobody joined is said plainly", async () => {
    const { s, a, b, t } = await setUp(false);
    await expect(a.send(t, "early")).rejects.toThrow(/Nobody else has joined/);
    await joinAll(b);
    const m = await a.send(t, "hello");
    expect(m).toMatchObject({ status: "sent", missed: ["u_carol"] });
    expect(s.deliveries().map((d) => d.user_id)).toEqual(["u_bob"]);
  }, T);

  it("a person the server adds to a group gets nothing until I accept them", async () => {
    const { s, a, b, t } = await setUp();
    const mallory = await member(s, "u_mallory");
    s.groups()[0]!.members.u_mallory = "joined";
    await expect(a.send(t, "private")).rejects.toMatchObject({ code: "group_changed" });
    expect(s.deliveries()).toHaveLength(0);
    expect(a.conversation(t)!.joining).toEqual(["u_mallory"]);
    // Their mail to me waits as well.
    await mallory.joinGroup((await mallory.groups())[0]!);
    await mallory.send(t, "hi all");
    expect(await a.sync()).toMatchObject({ received: 0, held: 1 });
    await a.acceptMembers(t, ["u_mallory"]);
    expect(await texts(a, t)).toEqual(["hi all"]);
    await a.send(t, "now you too");
    expect(s.deliveries().filter((d) => d.user_id === "u_mallory")).toHaveLength(1);
    void b;
  }, T);

  it("people who leave stop getting messages, and I cannot write after leaving", async () => {
    const { s, a, c, t } = await setUp();
    await c.leaveGroup(t);
    await a.send(t, "still here?");
    expect(s.deliveries().map((d) => d.user_id)).toEqual(["u_bob"]);
    await expect(c.send(t, "one more")).rejects.toThrow(/not in this group/);
  }, T);

  it("one member's changed key blocks the group until reviewed, and names them", async () => {
    const { s, a, t } = await setUp();
    await a.send(t, "one");
    const evil = await member(s, "u_mallory");
    s.tamper(({ devices }) => { const d = devices.find((x) => x.user_id === "u_bob")!; d.openpgp_key = evil.state.pgp!.publicKey; });
    await expect(a.send(t, "two")).rejects.toThrow(/Bob Example has new or changed keys/);
  }, T);

  it("goes to the others only when I say so if someone has no device", async () => {
    const { a, b, t } = await setUp();
    await a.send(t, "one");
    await b.revoke(b.deviceId);
    await expect(a.send(t, "two")).rejects.toMatchObject({ code: "no_devices", info: { users: ["u_bob"] } });
    expect(await a.send(t, "two", { skipMissing: true })).toMatchObject({ status: "sent", missed: ["u_bob"] });
  }, T);

  it("a one-to-one message cannot slip into a group, nor a group message into a conversation of two", async () => {
    const { s, a, b, t, conv } = await setUp();
    await b.check(["u_alice"]);
    const d = await direct(a, "u_bob");
    await a.send(d, "just us");
    await b.sync();
    await sendRaw(s, a, [b], { conv, body: "not a group message" });
    await sendRaw(s, a, [b], { conv: a.conversation(d)!.conv, body: "wrong place", group: { title: "", members: ["u_alice", "u_bob"], version: 1 } });
    expect(await b.sync()).toMatchObject({ received: 0, rejected: { u_alice: 2 } });
    expect(await texts(b, t)).toEqual([]);
    expect(await texts(b, "d:u_alice")).toEqual(["just us"]);
  }, T);

  it("does not open a group with people I did not choose", async () => {
    const s = server();
    const real = s.apiFor("u_alice");
    const a = await member(s, "u_alice", "openpgp", { ...real, createGroup: async (ids) => real.createGroup([...ids, "u_mallory"]) });
    await expect(a.startGroup(["u_bob", "u_carol"], "x")).rejects.toThrow(/did not choose/);
    expect(a.conversations()).toEqual([]);
  }, T);
});
