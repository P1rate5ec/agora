// @vitest-environment node
/**
 * The phone app has its own OpenPGP reader and writer (mobile/lib/agora/securemsg/openpgp). These two recorded files
 * keep both clients honest without either test run needing the other's toolchain:
 * - mobile/test/agora/fixtures/securemsg_web.json: made HERE with this client's code, opened by the phone's tests.
 *   Write it again with `AGORA_WRITE_PHONE_FIXTURE=1 npx vitest run src/lib/securemsg/__tests__/phone.test.ts`.
 * - mobile/test/agora/fixtures/securemsg_phone.json: made by the phone's code, opened HERE.
 *   Write it again with `AGORA_WRITE_WEB_FIXTURE=1 flutter test test/agora/securemsg/interop_test.dart`, after the first.
 * All keys in them are throwaway keys that exist only for these tests.
 */
import { PASS, direct, member, server } from "./helpers";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import * as openpgp from "openpgp";
import { argon2id } from "@noble/hashes/argon2.js";
import { b64e, hex, utf8 } from "../base";
import { openBackup } from "../backup";
import { decodeEnvelope } from "../envelope";
import { checkPublicKey, checkStatement, importKey, makeKey, openFrom, sealTo, signStatement, type MadeKey } from "../pgp";
import { pgpSafetyNumber } from "../safety";

const T = 120_000;
const dir = resolve(__dirname, "../../../../../mobile/test/agora/fixtures");
const webFile = resolve(dir, "securemsg_web.json");
const phoneFile = resolve(dir, "securemsg_phone.json");
type Keys = Record<string, MadeKey>;
const oid = { name: "Agora member" };

async function brought(o: object): Promise<MadeKey> {
  const k = (await openpgp.generateKey({ userIDs: [oid], format: "armored", ...o } as never)) as unknown as { privateKey: string };
  const { privateKey, publicKey, fpr } = await importKey(k.privateKey, "");
  return { privateKey, publicKey, fpr };
}

async function writeWebFixture(): Promise<void> {
  const keys: Keys = {
    phone: await makeKey(), web: await makeKey(), mallory: await makeKey(),
    ecc4: await brought({ type: "ecc" }), curve4: await brought({ type: "curve25519" }), p256: await brought({ type: "ecc", curve: "nistP256" }),
    p384: await brought({ type: "ecc", curve: "nistP384" }), p521: await brought({ type: "ecc", curve: "nistP521" }), rsa: await brought({ type: "rsa", rsaBits: 3072 }),
  };
  // An older program: no AEAD, so everything sent to it uses version 1 encrypted data.
  const old = await openpgp.generateKey({ type: "ecc", userIDs: [oid], format: "object", config: { aeadProtect: false } });
  keys.old4 = { privateKey: old.privateKey.armor(), publicKey: old.publicKey.armor(), fpr: old.publicKey.getFingerprint().toUpperCase() };
  const { phone, web, mallory } = keys as Record<"phone" | "web" | "mallory", MadeKey>;
  const text = "Lab notebook, page 14: \u00e9\u4e2d\ud83e\uddea";
  const good: { name: string; from: string; text?: string; size?: number; message: string }[] = [];
  for (const from of Object.keys(keys)) good.push({ name: `from ${from}`, from, text, message: await sealTo(utf8(text), [phone.publicKey], keys[from]!.privateKey) });
  good.push({ name: "to three devices", from: "web", text, message: await sealTo(utf8(text), [mallory.publicKey, phone.publicKey, keys.rsa!.publicKey], web.privateKey) });
  good.push({ name: "with a device that has no AEAD", from: "web", text, message: await sealTo(utf8(text), [keys.old4.publicKey, phone.publicKey], web.privateKey) });
  good.push({ name: "small padded", from: "web", size: 256, message: await sealTo(new Uint8Array(256).fill(7), [phone.publicKey], web.privateKey) });

  const o = openpgp;
  const priv = (k: MadeKey) => o.readPrivateKey({ armoredKey: k.privateKey });
  const to = await o.readKey({ armoredKey: phone.publicKey });
  const base = { aeadProtect: true, preferredAEADAlgorithm: o.enums.aead.ocb, preferredCompressionAlgorithm: o.enums.compression.uncompressed };
  const seal = async ({ config, ...x }: { config?: object; [k: string]: unknown }) => (await o.encrypt({ message: await o.createMessage({ binary: utf8(text) }), encryptionKeys: to, format: "armored", config: { ...base, ...config }, ...x } as never)) as unknown as string;
  // Several small chunks, whose places and total length must all check out (openpgp.js itself always uses one or two).
  good.push({ name: "many chunks", from: "web", size: 1000, message: await seal({ message: await o.createMessage({ binary: new Uint8Array(1000).fill(7) }), signingKeys: await priv(web), config: { aeadChunkSizeByte: 0 } }) });
  const signedByTwo = await seal({ signingKeys: [await priv(web), await priv(mallory)] });
  const bad: { name: string; why: string; from: string; message: string }[] = [
    { name: "not signed", why: "not one signed text", from: "web", message: await seal({}) },
    { name: "signed by someone else", why: "bad signature", from: "web", message: await seal({ signingKeys: await priv(mallory) }) },
    { name: "signed twice", why: "too many packets", from: "web", message: signedByTwo },
    { name: "compressed", why: "not one signed text", from: "web", message: await seal({ signingKeys: await priv(web), config: { preferredCompressionAlgorithm: o.enums.compression.zlib } }) },
    { name: "for another device", why: "not encrypted to this device", from: "web", message: await sealTo(utf8(text), [mallory.publicKey], web.privateKey) },
    { name: "to nobody in particular", why: "not encrypted to this device", from: "web", message: await seal({ signingKeys: await priv(web), wildcard: true }) },
    { name: "locked with a password", why: "not an encrypted message", from: "web", message: (await o.encrypt({ message: await o.createMessage({ binary: utf8(text) }), passwords: "x", signingKeys: await priv(web), format: "armored", config: base })) as string },
    { name: "signed but not encrypted", why: "not an encrypted message", from: "web", message: (await o.sign({ message: await o.createMessage({ binary: utf8(text) }), signingKeys: await priv(web), format: "armored" })) as string },
    { name: "a text document", why: "not one signed text", from: "web", message: await seal({ message: await o.createMessage({ text }), signingKeys: await priv(web) }) },
  ];

  const statement = "agora-securemsg/approve/v1|u_me|\u00e9";
  const proofs = await Promise.all(Object.entries(keys).map(async ([from, k]) => ({ from, statement, signature: await signStatement(statement, k.privateKey) })));

  const day = 86_400_000;
  const past = new Date(Date.now() - 400 * day);
  const gen = async (x: object) => (await o.generateKey({ type: "curve25519", userIDs: [oid], format: "object", config: { v6Keys: true, aeadProtect: true }, ...x } as never)) as unknown as { privateKey: openpgp.PrivateKey; publicKey: openpgp.PublicKey };
  const revoked = (await o.revokeKey({ key: (await gen({})).privateKey, format: "object" })) as unknown as { publicKey: openpgp.PublicKey };
  const revoked4 = (await o.revokeKey({ key: old.privateKey, format: "object" })) as unknown as { publicKey: openpgp.PublicKey };
  const cut = (await gen({})).privateKey;
  cut.subkeys[0] = await cut.subkeys[0]!.revoke(cut.keyPacket as openpgp.SecretKeyPacket);
  const signOnly = (await gen({})).publicKey;
  signOnly.subkeys = [];
  const mixed = (await gen({})).publicKey;
  mixed.subkeys = (await gen({})).publicKey.subkeys;
  const unusable = [
    { name: "ended", key: (await gen({ date: past, keyExpirationTime: 86400 })).publicKey.armor() },
    { name: "revoked", key: revoked.publicKey.armor() },
    { name: "revoked, version 4", key: revoked4.publicKey.armor() },
    { name: "its receiving part revoked", key: cut.toPublic().armor() },
    { name: "cannot receive", key: signOnly.armor() },
    { name: "someone else's receiving part", key: mixed.armor() },
    { name: "a short RSA key", key: (await o.generateKey({ type: "rsa", rsaBits: 2048, userIDs: [oid], format: "armored" })).publicKey },
    { name: "a curve Agora does not accept", key: (await o.generateKey({ type: "ecc", curve: "brainpoolP256r1", userIDs: [oid], format: "armored", config: { rejectCurves: new Set() } })).publicKey },
    { name: "a private key", key: web.privateKey },
  ];
  const ends = await gen({ date: new Date(1_790_000_000_000), keyExpirationTime: 30 * 86400 });

  const s = server();
  const b = await member(s, "u_bob");
  const a = await member(s, "u_alice");
  const t = await direct(a, "u_bob");
  await a.send(t, "history");
  await a.send(t, "brief", { ttl: 3600 });
  await b.sync();
  await b.send("d:u_alice", "an answer");
  await a.sync();
  await a.verify("u_bob", a.contact("u_bob").devices.map((d) => d.fpr));
  const file = await a.backup(PASS);
  const number = a.contact("u_bob").safety_number;
  // One whole Agora message, as it lies in the mailbox.
  await b.send("d:u_alice", "from the web");
  const item = (await s.apiFor("u_alice").fetch(a.deviceId)).items[0]!;

  const salt = new Uint8Array(16).map((_, i) => i);
  writeFileSync(webFile, `${JSON.stringify({
    about: "Made by web/src/lib/securemsg/__tests__/phone.test.ts. Throwaway keys, used only by tests.",
    keys, good, bad, proofs, unusable, ends: { key: ends.publicKey.armor(), at: 1_790_000_000 + 30 * 86400 },
    safety: { a: "u_alice", fa: [web.fpr, keys.ecc4!.fpr], b: "u_bob", fb: [phone.fpr], number: pgpSafetyNumber("u_alice", [web.fpr, keys.ecc4!.fpr], "u_bob", [phone.fpr]) },
    backup: { user: "u_alice", passphrase: PASS, file, number, fpr: a.state.fpr, bob: b.state.fpr },
    mail: { item, me: { user: "u_alice", device: a.deviceId }, my_key: a.state.pgp!.privateKey, sender_key: b.state.pgp!.publicKey, body: "from the web" },
    kdf: { passphrase: "caf\u00e9 correct horse", decomposed: "cafe\u0301 correct horse", salt: b64e(salt), m: 65536, t: 3, p: 1, key: hex(argon2id(utf8("caf\u00e9 correct horse"), salt, { m: 65536, t: 3, p: 1, dkLen: 32 })) },
  }, null, 1)}\n`);
}

describe("the phone's messages", () => {
  it.runIf(process.env.AGORA_WRITE_PHONE_FIXTURE)("writes the file the phone's tests read", writeWebFixture, T);

  it.runIf(existsSync(phoneFile) && !process.env.AGORA_WRITE_PHONE_FIXTURE)("are read here, keys and proofs too", async () => {
    const web = JSON.parse(readFileSync(webFile, "utf8")) as { keys: Keys };
    const f = JSON.parse(readFileSync(phoneFile, "utf8")) as {
      key: { publicKey: string; privateKey: string; fpr: string }; text: string; large_byte: number;
      messages: { name: string; to: string[]; size?: number; message: string }[]; statement: string; proof: string;
      envelope: { to: string; message: string; body: string; user: string }; backup: { file: string; passphrase: string; user: string; bodies: string[] };
    };
    expect(await checkPublicKey(f.key.publicKey, true)).toMatchObject({ fpr: f.key.fpr, expires: null, userIDs: ["Agora member"], algorithm: "ed25519" });
    expect((await openpgp.readPrivateKey({ armoredKey: f.key.privateKey })).getFingerprint().toUpperCase()).toBe(f.key.fpr);
    let opened = 0;
    for (const m of f.messages) for (const to of m.to) {
      const got = await openFrom(m.message, f.key.publicKey, web.keys[to]!.privateKey);
      if (m.size) expect([got.length, got.every((x) => x === f.large_byte)], m.name).toEqual([m.size, true]);
      else expect(new TextDecoder().decode(got), m.name).toBe(f.text);
      await expect(openFrom(m.message, web.keys.mallory!.publicKey, web.keys[to]!.privateKey)).rejects.toThrow(/signature/);
      opened++;
    }
    expect(opened).toBeGreaterThan(10);
    expect(await checkStatement(f.statement, f.proof, f.key.publicKey)).toBe(true);
    expect(await checkStatement(`${f.statement}x`, f.proof, f.key.publicKey)).toBe(false);
    const env = decodeEnvelope(await openFrom(f.envelope.message, f.key.publicKey, web.keys[f.envelope.to]!.privateKey));
    expect(env).toMatchObject({ body: f.envelope.body, from: { user: f.envelope.user, fpr: f.key.fpr } });
    const b = await openBackup(f.backup.file, f.backup.passphrase);
    expect(b.user_id).toBe(f.backup.user);
    expect(b.messages.map((m) => m.body)).toEqual(f.backup.bodies);
  }, T);
});
