// @vitest-environment node
import { direct, member, server, texts, PASS } from "./helpers";
import { describe, expect, it } from "vitest";
import * as openpgp from "openpgp";
import { SecureDevice } from "../client";
import { checkPublicKey, checkStatement, exportPrivate, importKey, makeKey, openFrom, sealTo, signStatement, fingerprintOf } from "../pgp";
import { utf8 } from "../base";

const T = 60_000;
const real = { name: "Real Name", email: "real@example.org" };
const own = (o: object = {}) => openpgp.generateKey({ type: "ecc", userIDs: [real], format: "armored", ...o } as never) as unknown as Promise<{ privateKey: string; publicKey: string; revocationCertificate: string }>;

describe("keys made here", () => {
  it("are v6, nameless, and hold no contact details", async () => {
    const k = await makeKey();
    expect(k.fpr).toMatch(/^[0-9A-F]{64}$/);
    expect(await checkPublicKey(k.publicKey, true)).toMatchObject({ userIDs: ["Agora member"], expires: null });
    expect(k.publicKey).not.toMatch(/PRIVATE|Version|Comment/);
  });
  it("sign, encrypt, and insist on the one pinned signer", async () => {
    const [a, b, m] = [await makeKey(), await makeKey(), await makeKey()];
    const c = await sealTo(utf8("lab notebook p.14"), [b.publicKey], a.privateKey);
    expect(c.startsWith("-----BEGIN PGP MESSAGE-----\n\n")).toBe(true); // no armor headers
    expect(new TextDecoder().decode(await openFrom(c, a.publicKey, b.privateKey))).toBe("lab notebook p.14");
    await expect(openFrom(c, m.publicKey, b.privateKey)).rejects.toThrow(/signature/);
    await expect(openFrom(c, a.publicKey, m.privateKey)).rejects.toThrow(/decrypt/);
    const unsigned = await openpgp.encrypt({ message: await openpgp.createMessage({ binary: utf8("x") }), encryptionKeys: await openpgp.readKey({ armoredKey: b.publicKey }) }) as string;
    await expect(openFrom(unsigned, a.publicKey, b.privateKey)).rejects.toThrow(/signature/);
  });
  it("prove statements word for word", async () => {
    const k = await makeKey();
    const sig = await signStatement("agora|x", k.privateKey);
    expect(await checkStatement("agora|x", sig, k.publicKey)).toBe(true);
    expect(await checkStatement("agora|y", sig, k.publicKey)).toBe(false);
    expect(await checkStatement("agora|x", "junk", k.publicKey)).toBe(false);
  });
});

describe("bringing your own key", () => {
  it("publishes a copy without name, e-mail or other people's signatures, and works both ways", async () => {
    const mine = await own({ passphrase: "old pass" });
    const friend = await own();
    const signed = await (await openpgp.readPrivateKey({ armoredKey: (await own()).privateKey })).toPublic();
    void signed;
    const certified = await (await openpgp.decryptKey({ privateKey: await openpgp.readPrivateKey({ armoredKey: mine.privateKey }), passphrase: "old pass" }))
      .signPrimaryUser([await openpgp.readPrivateKey({ armoredKey: friend.privateKey })]) as openpgp.PrivateKey;
    const p = await importKey(certified.armor(), "");
    expect(p.removed).toEqual(["Real Name <real@example.org>"]);
    expect(p.fpr).toBe(await fingerprintOf(mine.publicKey));
    const s = server();
    const a = await member(s, "u_alice");
    const b = await SecureDevice.create({ api: s.apiFor("u_bob"), userId: "u_bob", mode: "openpgp", passphrase: PASS, ownKey: p });
    const up = await openpgp.readKey({ armoredKey: s.devices().find((d) => d.user_id === "u_bob")!.openpgp_key! });
    expect(up.getUserIDs()).toEqual(["Agora member"]);
    expect(up.users.flatMap((u) => u.otherCertifications)).toEqual([]);
    expect(Buffer.from(up.write()).toString("latin1")).not.toMatch(/Real|example/);
    const t = await direct(a, "u_bob");
    await a.send(t, "hi");
    expect((await b.sync()).received).toBe(1);
    await b.send("d:u_alice", "hello back");
    await a.sync();
    expect(await texts(a, t)).toEqual(["hi", "hello back"]);
  }, T);

  it("asks for the right passphrase and the right kind of block", async () => {
    const mine = await own({ passphrase: "old pass" });
    await expect(importKey(mine.privateKey, "nope")).rejects.toThrow(/current passphrase/);
    await expect(importKey(mine.publicKey, "")).rejects.toThrow(/public key/);
    await expect(importKey("hello", "")).rejects.toThrow(/not a readable/);
  }, T);

  it("refuses expired, ending, revoked and weak keys before anything is sent", async () => {
    const day = 86_400;
    const past = (days: number) => new Date(Date.now() - days * day * 1000);
    await expect(importKey((await own({ date: past(10), keyExpirationTime: day })).privateKey, "")).rejects.toThrow(/expired/);
    await expect(importKey((await own({ keyExpirationTime: 3 * day })).privateKey, "")).rejects.toThrow(/within 7 days/);
    const k = await own();
    const revoked = await openpgp.revokeKey({ key: await openpgp.readPrivateKey({ armoredKey: k.privateKey }), format: "armored" });
    await expect(importKey(revoked.privateKey, "")).rejects.toThrow(/revoked/);
    const rsa = await openpgp.generateKey({ type: "rsa", rsaBits: 2048, userIDs: [real], format: "armored" });
    await expect(importKey(rsa.privateKey, "")).rejects.toThrow(/2048 bits/);
  }, T);

  it("keeps the end date, and does not revive a cancelled part", async () => {
    const k = await own({ keyExpirationTime: 30 * 86_400 });
    const p = await importKey(k.privateKey, "");
    expect(Math.round((p.expires! - Date.now()) / 86_400_000)).toBe(30);
    const two = await openpgp.generateKey({ type: "ecc", userIDs: [real], subkeys: [{}, {}], format: "object" });
    const key = two.privateKey;
    key.subkeys[0] = await key.subkeys[0]!.revoke(key.keyPacket as openpgp.SecretKeyPacket);
    const copy = await openpgp.readKey({ armoredKey: (await importKey(key.armor(), "")).publicKey });
    expect(copy.subkeys.map((s) => s.getFingerprint())).toEqual([key.subkeys[1]!.getFingerprint()]);
  }, T);

  it("exports the private key only locked", async () => {
    const k = await makeKey();
    const out = await openpgp.readPrivateKey({ armoredKey: await exportPrivate(k.privateKey, PASS) });
    expect(out.isDecrypted()).toBe(false);
    expect((await openpgp.decryptKey({ privateKey: out, passphrase: PASS })).isDecrypted()).toBe(true);
  }, T);
});
