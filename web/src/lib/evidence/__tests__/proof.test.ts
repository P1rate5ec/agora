import { describe, expect, it } from "vitest";
import { sha256Hex } from "@/lib/browserCrypto";
import { fingerprintFile, sizeLabel } from "../fingerprint";
import { blind, checkProof, checkProofs, newCode, readProofs, textSha256, type ProofFile } from "../proof";
import real from "./proofs.json";

// proofs.json was written by the services (seal proof and record export routes, test signing key) for the text below.
const TEXT = "soil core protocol\n";
const FILE = textSha256(TEXT);
const keys = real.keys.keys.map((k) => k.public_key);
const plain = real.plain as unknown as ProofFile;
const blinded = real.blinded as unknown as ProofFile;
const states = (p: ProofFile, file: string | null = FILE, k: string[] | null = keys, code = "") => Object.fromEntries(checkProof(p, file, k, code).checks.map((c) => [c.id, c.state]));

describe("proof files from the server, checked in the browser", () => {
  it("accepts the sealed file and nothing else", () => {
    for (const p of [plain, blinded]) {
      expect(checkProof(p, FILE, keys).verdict).toBe("ok");
      expect(checkProof(p, textSha256(TEXT + " "), keys).verdict).toBe("bad");
    }
  });
  it("finds a changed time, seal, link or signature", () => {
    const at = "2020-01-01T00:00:00+00:00";
    const local = plain.proofs[0]!;
    expect(states({ ...plain, sealed_at: at }).entry).toBe("bad");
    expect(states({ ...plain, sealed_at: at, proofs: [{ ...local, data: { ...local.data, at } }] })).toMatchObject({ entry: "bad", signature: "bad" });
    expect(states({ ...plain, sha256: "a".repeat(64) })).toMatchObject({ file: "bad", entry: "bad" });
    expect(states({ ...plain, proofs: [] }).entry).toBe("bad");
    expect(states({ ...plain, signature: { ...plain.signature!, signature: "00".repeat(64) } }).signature).toBe("bad");
    expect(states({ ...plain, signature: { public_key: "zz", signature: "1" } }).signature).toBe("bad");
  });
  it("does not call a file signed by Agora without knowing Agora's key", () => {
    expect(checkProof(plain, FILE, ["b".repeat(64)]).verdict).toBe("bad");
    expect(checkProof(plain, FILE, null).verdict).toBe("unknown");
    expect(checkProof({ ...plain, signature: null }, FILE, keys).verdict).toBe("unknown");
  });
  it("needs the secret code of a private seal, and cannot be guessed without it", () => {
    const code = blinded.blinding!.salt!;
    const without = { ...blinded, blinding: { ...blinded.blinding!, salt: null } };
    expect(blinded.sha256).not.toBe(FILE);
    expect(states(without).file).toBe("unknown");
    expect(states(without, FILE, keys, code).file).toBe("ok");
    expect(states(without, FILE, keys, newCode()).file).toBe("bad");
    expect(blind(FILE, code)).toBe(blinded.sha256);
  });
  it("labels a test timestamp as worth nothing", () => {
    const p = { ...plain, sandbox: true, proofs: [...plain.proofs, { method: "rfc3161", status: "complete", data: { sandbox: true } }] };
    expect(checkProof(p, FILE, keys).checks.find((c) => c.id === "outside")).toMatchObject({ state: "unknown", text: expect.stringMatching(/test and proves nothing/) });
  });
  it("reads the proof inside a record download, and every version in it", () => {
    expect(readProofs(JSON.stringify(real.record))).toHaveLength(1);
    const many = readProofs(JSON.stringify({ format: "agora-ip-record/v1", proof: { ...plain, sha256: "a".repeat(64) }, earlier_proofs: [{ version: 1, proof: plain }, null] }));
    expect(many).toHaveLength(2);
    expect(checkProofs(many, FILE, keys).verdict).toBe("ok");
    expect(readProofs(JSON.stringify({ format: "agora-ip-trail/v1", proofs: { a: plain, b: blinded } }))).toHaveLength(2);
  });
  it("refuses other files with a clear sentence", () => {
    for (const t of ["", "hello", "null", "[]", "{}", '{"proofs":[]}', '{"format":"agora-seal-proof/v1","sha256":"x","proofs":[]}']) expect(() => readProofs(t)).toThrow(/proof/);
  });
});

describe("file fingerprints", () => {
  it("gives the same result for small files and files read in pieces", async () => {
    const f = new Blob([TEXT]);
    expect(await fingerprintFile(f)).toBe(FILE);
    const parts = [TEXT.slice(0, 5), TEXT.slice(5)].map((x) => new TextEncoder().encode(x));
    const big = { size: 64 * 1024 * 1024, stream: () => new ReadableStream({ start(c) { parts.forEach((p) => c.enqueue(p)); c.close(); } }) } as unknown as Blob;
    expect(await fingerprintFile(big)).toBe(await sha256Hex(f));
    expect(sizeLabel(1500)).toBe("1.5 kB");
  });
});
