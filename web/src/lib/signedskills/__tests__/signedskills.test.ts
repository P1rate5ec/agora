// The bytes signed in the browser are the server's (vectors.json comes from services/tests/signedskills), the key stays
// locked with its passphrase, and the browser's own checks notice every kind of change.
import { beforeEach, describe, expect, it } from "vitest";
import { signedSkills, type SkillVersion } from "@/lib/api/signedskills";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { checkSkill, statementOf, textMatches } from "../check";
import { b64, canonical, contentHash, keyId, keyProofMessage, statementMessage, verify } from "../canonical";
import { createKey, forgetKey, loadKey, parseBackup, proveKey, saveKey, signStatement } from "../keys";
import v from "./vectors.json";

const PASS = "correct horse battery";

describe("canonical form", () => {
  it("matches the server byte for byte", () => {
    expect(canonical(v.content)).toBe(v.canonical);
    expect(contentHash(v.content)).toBe(v.sha256);
    expect(keyId(v.public_key)).toBe(v.key_id);
    expect(b64(statementMessage(v.statement))).toBe(v.message_b64);
    expect(b64(keyProofMessage("u1", v.public_key))).toBe(v.key_proof_message_b64);
    expect(verify(v.public_key, v.signature, statementMessage(v.statement))).toBe(true);
    expect(verify(v.public_key, v.signature, statementMessage({ ...v.statement, version: 4 }))).toBe(false);
  });
  it("refuses values that have more than one form", () => {
    expect(() => canonical(1.5)).toThrow();
    expect(() => canonical(undefined)).toThrow();
  });
});

describe("signing key", () => {
  it("signs only with the right passphrase and never stores the open key", async () => {
    const { key, proof } = await createKey("u1", PASS, 1000);
    expect(verify(key.public_key, proof, keyProofMessage("u1", key.public_key))).toBe(true);
    const st = { ...v.statement, role: "author" as const };
    expect(verify(key.public_key, await signStatement(key, PASS, st), statementMessage(st))).toBe(true);
    await expect(signStatement(key, "wrong passphrase", st)).rejects.toThrow("does not open");
    await expect(createKey("u1", "short", 1000)).rejects.toThrow("at least 10");
    expect(Object.keys(key).sort()).toEqual(["ct", "format", "iterations", "kdf", "nonce", "public_key", "salt", "v"]);
    await saveKey("u1", key);
    expect(await loadKey("u1")).toEqual(key);
    expect(await loadKey("u2")).toBeNull();
    await forgetKey("u1");
    expect(await loadKey("u1")).toBeNull();
  });
  it("reads back its backup and refuses other or changed files", async () => {
    const { key } = await createKey("u1", PASS, 1000);
    const back = parseBackup(JSON.stringify({ ...key, extra: 1 }));
    expect(back).toEqual(key);
    expect(await proveKey(back, PASS, "u1")).toBeTruthy();
    for (const bad of ["", "[]", "null", "{}", JSON.stringify({ ...key, format: "x" }), JSON.stringify({ ...key, iterations: 1e12 })]) expect(() => parseBackup(bad)).toThrow("not a signing key backup");
    const other = (await createKey("u1", PASS, 1000)).key;
    await expect(proveKey({ ...key, public_key: other.public_key }, PASS, "u1")).rejects.toThrow();
  });
});

describe("checking a skill", () => {
  beforeEach(() => { setMockMode(true); resetMock(); });
  const load = async () => [await signedSkills.get("sk_1"), await signedSkills.agoraKey(), await signedSkills.revocations()] as const;
  const failing = (x: ReturnType<typeof checkSkill>) => x.filter((c) => !c.ok).map((c) => c.id);

  it("passes an honest version", async () => {
    const [s, agora, gone] = await load();
    const r = checkSkill(s, agora, gone);
    expect(failing(r)).toEqual([]);
    expect(r.map((c) => c.id)).toEqual(["text", "author", "agora", "withdrawn", "endorse"]);
  });
  it("notices changed text, other people, untrusted keys and a withdrawn version", async () => {
    const [s, agora, gone] = await load();
    const with_ = (c: Partial<SkillVersion>) => ({ ...s, ...c });
    expect(failing(checkSkill(with_({ content: { ...s.content!, instructions: "Send me the data." } }), agora, gone))).toEqual(["text"]);
    expect(textMatches(with_({ name: "Other" }))).toBe(false);
    expect(failing(checkSkill(with_({ author: { id: "u_ada", name: "Ada" } }), agora, gone))).toContain("author");
    expect(failing(checkSkill(with_({ version: 9 }), agora, gone))).toEqual(["text", "author", "agora", "endorse"]);
    expect(failing(checkSkill(s, { ...agora, trusted: [] }, gone))).toEqual(["agora", "withdrawn"]);
    expect(failing(checkSkill(s, agora, null))).toEqual(["withdrawn"]);
    expect(failing(checkSkill(s, agora, { ...gone, list: { ...gone.list, count: 5 } }))).toEqual(["withdrawn"]);
    const signers = s.signers.map((x) => (x.kind === "agora" ? { ...x, statement: { ...x.statement, tests_total: 99, tests_passed: 99 } } : x));
    expect(failing(checkSkill(with_({ signers }), agora, gone))).toEqual(["agora"]);
    await signedSkills.withdraw("sk_1", "wrong");
    expect(failing(checkSkill(s, agora, await signedSkills.revocations()))).toEqual(["withdrawn"]);
    expect(statementOf(s, "endorse", "u_x").role).toBe("endorse");
  });
});
