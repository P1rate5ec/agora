// The package a seller makes and a buyer opens, against values made by the server's Python libraries.
import { webcrypto } from "node:crypto";
import { Blob as NodeBlob } from "node:buffer";
import { describe, expect, it } from "vitest";
import { encryptFile, sha256Hex } from "@/lib/browserCrypto";
import { fingerprintFile } from "@/lib/evidence/fingerprint";
import { openPackage, WrongFile } from "../openPackage";
import { keeps, lookAt, twice } from "../fileCheck";
import type { Claim } from "@/lib/api/lookthenpay";

const blob = (...parts: Uint8Array[]) => new NodeBlob(parts as never[]) as unknown as Blob;
const text = (s: string) => new TextEncoder().encode(s);
const PY = { // cryptography's AESGCM and hashlib
  key: "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=", sealed: "ZGVmZ2hpamtsbW5vIX/yAQsq4F2hB1XZ9ldgFPhEHPVLv969Gz4IeVJrpg==",
  plain: "id,größe\n1,2\n", sha: "addb33b86a99f9c03c199abab5c712d28621321db2b7281d97c6bf6745eac4df",
};
const sealed = Uint8Array.from(atob(PY.sealed), (c) => c.charCodeAt(0));

describe("the encrypted package", () => {
  it("opens what the server's library made", async () => {
    expect(new TextDecoder().decode(await openPackage(blob(sealed), PY.key, PY.sha))).toBe(PY.plain);
  });
  it("uses a new key and a new nonce every time, and the hash is of nonce and content together", async () => {
    const file = blob(text(PY.plain));
    const made = await Promise.all([1, 2, 3].map(() => encryptFile(file)));
    const raw = await Promise.all(made.map((m) => (m.ciphertext as Blob & { arrayBuffer?: unknown }).arrayBuffer ? m.ciphertext.arrayBuffer() : new Response(m.ciphertext).arrayBuffer()));
    expect(new Set(made.map((m) => m.keyB64)).size).toBe(3);
    expect(new Set(raw.map((r) => new Uint8Array(r).subarray(0, 12).join())).size).toBe(3);
    for (const [i, r] of raw.entries()) {
      expect(r.byteLength).toBe(text(PY.plain).length + 12 + 16);
      expect(Buffer.from(await webcrypto.subtle.digest("SHA-256", r)).toString("hex")).toBe(made[i]!.sha256);
      expect(new TextDecoder().decode(await openPackage(blob(new Uint8Array(r)), made[i]!.keyB64, PY.sha))).toBe(PY.plain);
    }
  });
  it("gives out nothing for a wrong key, a changed byte, a cut file, a broken key or another file", async () => {
    const wrongKey = btoa(String.fromCharCode(...new Uint8Array(32)));
    const at = (i: number) => { const c = sealed.slice(); c[i]! ^= 1; return blob(c); };
    for (const [b, k, sha] of [[blob(sealed), wrongKey, PY.sha], [at(0), PY.key, PY.sha], [at(20), PY.key, PY.sha], [at(sealed.length - 1), PY.key, PY.sha],
      [blob(sealed.subarray(0, 30)), PY.key, PY.sha], [blob(), PY.key, PY.sha], [blob(sealed), "AAEC", PY.sha], [blob(sealed), "not base64!", PY.sha], [blob(sealed), PY.key, "0".repeat(64)]] as const) {
      await expect(openPackage(b, k, sha)).rejects.toBeInstanceOf(WrongFile);
    }
  });
});

it("a large file read in pieces has the fingerprint Python gives", async () => {
  const size = 33 * 1024 * 1024 + 7;
  const pattern = Uint8Array.from({ length: 251 * 4096 }, (_, i) => i % 251);
  const parts: Uint8Array[] = [];
  for (let left = size; left > 0; left -= pattern.length) parts.push(pattern.subarray(0, Math.min(left, pattern.length)));
  const file = blob(...parts);
  const seen: number[] = [];
  const want = "e63a745555ee0659400dcb4534b432047284ae5a138338ab6a7aa827483719b9";
  expect(await fingerprintFile(file, (x) => seen.push(x))).toBe(want);
  expect(seen.length).toBeGreaterThan(1); // really in pieces
  expect(seen.at(-1)).toBe(1);
  expect(await sha256Hex(file)).toBe(want);
}, 30_000);

describe("tricks with names, like the server", () => {
  const claim = (kind: Claim["kind"], params: Claim["params"]): Claim => ({ id: "a", kind, params });
  it("does not vouch for a column whose name appears twice", () => {
    const look = lookAt(text("age,age\n5,900\n"));
    expect(keeps(claim("column_range", { column: "age", min: 0, max: 10 }), look, "")).toBe(false);
    expect(keeps(claim("row_count_at_least", { min: 1 }), look, "")).toBe(true);
  });
  it("finds a formula in the first line", () => {
    expect(keeps(claim("no_formulas", {}), lookAt(text("=cmd(),b\n1,2\n")), "")).toBe(false);
  });
  it("refuses JSON that gives a name twice", () => {
    expect(twice('{"a":1,"\\u0061":2}')).toBe(true);
    expect(twice('[{"a":{"a":1},"b":["a","a"]},{"a":2}]')).toBe(false);
    expect(lookAt(text('{"metrics":{"acc":0.99,"acc":0.1}}')).metrics).toBeUndefined();
    expect(lookAt(text('{"a":1,"a":2}\n{"a":3}\n')).format).not.toBe("jsonl");
  });
  it("does not read a row of more than 8 MiB", () => {
    expect(lookAt(text(`a,b\n1,${"x".repeat(8 * 1024 * 1024 + 1)}\n`)).format).toBeNull();
  });
});
