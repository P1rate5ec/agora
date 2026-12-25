import { describe, expect, it } from "vitest";
import { b64e, commitment, encryptEntry, generateIdentity, sha256Hex } from "../crypto";
import { checkProof, formatSize, makeProof, openContent, previewKind, readMeta, safeFileName } from "../entries";

const te = new TextEncoder();

describe("opened content", () => {
  it("reads a file back, byte for byte, and checks it against the sealed value", async () => {
    const me = await generateIdentity();
    const bytes = new Uint8Array([0, 1, 2, 255]);
    const { body, key } = await encryptEntry(bytes, me.publicKeyB64, { title: "Run 7", meta: { file: { name: "a.bin", type: "", size: 4 } } });
    const c = await openContent(body, key);
    expect([c.title, c.file?.name, c.matchesSeal]).toEqual(["Run 7", "a.bin", true]);
    expect(c.bytes).toEqual(bytes);
    expect((await openContent({ ...body, sha256: "0".repeat(64) }, key)).matchesSeal).toBe(false);
  });
  it("does not trust names and fields from whoever made it", () => {
    expect(safeFileName("../../etc/pass\u202egnp.exe")).toBe("etcpassgnp.exe");
    expect(safeFileName("...")).toBe("file");
    expect(readMeta({ title: 3, file: { name: 4 }, commit_salt: "%%" })).toEqual({ title: "", file: null, salt: null });
  });
  it("shows only what is safe to show", () => {
    const f = (name: string, type: string, bytes = te.encode("a")) => previewKind({ file: { name, type, size: 1 }, bytes: bytes as Uint8Array<ArrayBuffer> });
    expect(f("a.png", "image/png")).toBe("picture");
    expect(f("a.svg", "image/svg+xml")).toBe("none");
    expect(f("a.pdf", "application/pdf")).toBe("none");
    expect(f("a.csv", "")).toBe("text");
    expect(f("a.txt", "text/plain", new Uint8Array([255, 254, 0]))).toBe("none");
    expect(formatSize(749_800)).toBe("750 KB");
  });
});

describe("proof files", () => {
  const salt = new Uint8Array(32).fill(5) as Uint8Array<ArrayBuffer>;
  async function proof(over: Record<string, unknown> = {}) {
    const sha256 = await commitment(te.encode("idea"), salt);
    const d = { seq: 7, prev_hash: "0".repeat(64), sha256, seal_id: "seal_1", at: "2026-12-01T10:00:00+00:00" };
    const entry_hash = await sha256Hex(te.encode(["agora-seal-chain/v1", d.seq, d.prev_hash, d.sha256, d.seal_id, d.at].join("|")));
    return JSON.stringify(makeProof({ sha256, commit_alg: "hmac-sha256-salted/v2" }, salt,
      { proofs: [{ method: "local_chain", status: "complete", data: { ...d, entry_hash, ...over } }, { method: "rfc3161", status: "complete", data: {} }] }));
  }
  it("matches the exact content and its time record, nothing else", async () => {
    const p = await proof();
    expect(p).toContain(b64e(salt)); // without the salt nobody could check it later
    expect(await checkProof(p, te.encode("idea"))).toMatchObject({ content: true, stamp: true, ref: { at: "2026-12-01T10:00:00+00:00" } });
    expect((await checkProof(p, te.encode("idea "))).content).toBe(false);
  });
  it("does not report a time from an altered record", async () => {
    expect(await checkProof(await proof({ at: "2020-01-01T00:00:00+00:00" }), te.encode("idea"))).toMatchObject({ content: true, stamp: false, ref: null });
    await expect(checkProof("{}", te.encode("x"))).rejects.toThrow(/not a vault proof/);
  });
});
