/* eslint-disable */
// The web client's side of the web <-> phone vault check; how to run it: vault_web_interop.config.mjs.
import fs from "node:fs";
import path from "node:path";
import { decryptMeta, encryptEntry, exportIdentity, importIdentity, importIdentityRaw, parseWrappedIdentity, unwrapKey, wrapKey, b64e, b64d } from "@/lib/vault/crypto";
import { checkProof, makeProof, openContent } from "@/lib/vault/entries";
import { combineShares, decryptBackup, encryptBackup, formatRecoveryKey, makeShareEnvelopes, parseRecoveryKey, rewrapShare, safetyCode } from "@/lib/crypto/recovery";
import { split } from "@/lib/crypto/shamir";

const file = (n: string) => path.join(import.meta.dirname, n);
const json = (n: string) => JSON.parse(fs.readFileSync(file(n), "utf8"));
const enc = new TextEncoder();
const ids = json("vault_people.json") as Record<string, { private_key: string; public_key: string }>;
const person = (n: string) => importIdentityRaw(ids[n]!.private_key, ids[n]!.public_key);
const FILE = new Uint8Array(2000).map((_, i) => (i * 31) % 256);
const NOTE = "Idée: \u571f\u58cc ✓ 🌱\nline two";

async function rawMeta(body: { encrypted_meta: { nonce: string; ct: string } }, key: Uint8Array) {
  const k = await crypto.subtle.importKey("raw", key as BufferSource, "AES-GCM", false, ["decrypt"]);
  return new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64d(body.encrypted_meta.nonce),
    additionalData: enc.encode("agora-vault/v1|meta") }, k, b64d(body.encrypted_meta.ct)));
}

it.runIf(process.env.WRITE)("writes vault_web.json", async () => {
  const [ada, bob, temp] = [await person("ada"), await person("bob"), await person("temp")];
  const note = await encryptEntry(NOTE, ada.publicKeyB64, { title: "Título 🌱", kind: "method" });
  const doc = await encryptEntry(FILE, ada.publicKeyB64, { kind: "file", title: "Run 7", meta: { file: { name: "run 7.bin", type: "application/octet-stream", size: FILE.length } } });
  const salt = b64d(((await decryptMeta(note.body.encrypted_meta, note.key)) as any).commit_salt);
  const seal = { seal_id: "seal_1", sha256: note.body.sha256, proofs: [{ method: "local_chain", status: "complete",
    data: { seq: 7, prev_hash: "0".repeat(64), sha256: note.body.sha256, seal_id: "seal_1", at: "2026-12-01T10:00:00+00:00", entry_hash: "" } }], note: null, empty: [], none: {} };
  const d = seal.proofs[0]!.data;
  const h = new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(["agora-seal-chain/v1", d.seq, d.prev_hash, d.sha256, d.seal_id, d.at].join("|"))));
  d.entry_hash = Array.from(h, (x) => x.toString(16).padStart(2, "0")).join("");
  const rkey = await parseRecoveryKey("0410-6105-0R3G-G28A-1C60-T3GF-208H-44RM-2MB1-E60S-38DH-R78Y-3WG0-3BCQ");
  const bundle = { v: 1 as const, created: "2026-12-07T00:00:00.000Z", vault: ids.ada! };
  const shares = await makeShareEnvelopes(rkey, "u_ada", 2, ["bob", "cy", "di"].map((n) => ({ id: `u_${n}`, publicKeyB64: ids[n]!.public_key })));
  const det = split(rkey, 4, 3, (n) => new Uint8Array(Array.from({ length: n }, (_, i) => (7 * i + 3) % 256)));
  fs.writeFileSync(file("vault_web.json"), JSON.stringify({
    note: { body: note.body, text: NOTE, title: "Título 🌱", key: b64e(note.key), meta_plaintext: await rawMeta(note.body, note.key), for_bob: await wrapKey(note.key, bob.publicKeyB64) },
    file: { body: doc.body, bytes: b64e(FILE), key: b64e(doc.key), meta_plaintext: await rawMeta(doc.body, doc.key) },
    key_file: { passphrase: "correct hörse battery", text: JSON.stringify(await exportIdentity(ada, "correct hörse battery", 2000), null, 2) },
    proof: { seal, text: JSON.stringify(makeProof(note.body, salt, seal), null, 2) },
    recovery: { key: await formatRecoveryKey(rkey), backup: await encryptBackup(rkey, "u_ada", bundle), created: bundle.created, shares, split_4_3: det.map(b64e),
      rewrapped: [await rewrapShare(shares[0]!.envelope, bob, temp.publicKeyB64, "u_ada"), await rewrapShare(shares[2]!.envelope, await person("di"), temp.publicKeyB64, "u_ada")],
      safety_code: await safetyCode(temp.publicKeyB64) },
  }, null, 1) + "\n");
});

it("opens everything the phone made", async () => {
  const p = json("vault_phone.json");
  const [ada, bob, temp] = [await person("ada"), await person("bob"), await person("temp")];
  const note = await openContent(p.note.body, await unwrapKey(p.note.body.owner_wrapped_key, ada));
  expect([note.title, new TextDecoder().decode(note.bytes), note.matchesSeal, note.file]).toEqual(["Título 🌱", NOTE, true, null]);
  const shared = await openContent(p.note.body, await unwrapKey(p.note.for_bob, bob));
  expect(shared.matchesSeal).toBe(true);
  const doc = await openContent(p.file.body, await unwrapKey(p.file.body.owner_wrapped_key, ada));
  expect(doc.bytes).toEqual(FILE);
  expect([doc.file, doc.title, doc.matchesSeal]).toEqual([{ name: "run 7.bin", type: "application/octet-stream", size: 2000 }, "Run 7", true]);
  const back = await importIdentity(parseWrappedIdentity(p.key_file.text), p.key_file.passphrase);
  expect(back.publicKeyB64).toBe(ada.publicKeyB64);
  expect((await openContent(p.note.body, await unwrapKey(p.note.body.owner_wrapped_key, back))).matchesSeal).toBe(true);
  expect(await checkProof(p.proof.text, enc.encode(NOTE))).toMatchObject({ content: true, stamp: true });
  const key = await parseRecoveryKey(p.recovery.key);
  expect((await decryptBackup(key, "u_ada", p.recovery.backup)).vault).toEqual(ids.ada);
  const pieces = [await rewrapShare(p.recovery.shares[1].envelope, await person("cy"), temp.publicKeyB64, "u_ada"), p.recovery.rewrapped[0]];
  expect(await combineShares(pieces, temp, "u_ada", p.recovery.backup.key_check)).toEqual(key);
});
