import { describe, expect, it } from "vitest";
import { b64d, commitment } from "@/lib/vault/crypto";
import { fileBlob, isKey, keyFile, MAX_FILE, pack, readFileForPackage, readKeyFile, savedKeys, saveKey, sealForTeam, unpack } from "../seal";
import vector from "./vector.json";

const AAD = new TextEncoder().encode("agora-blindvalidation/v1|prediction");
async function open(payload: string, opening: string): Promise<Uint8Array<ArrayBuffer>> {
  const ct = b64d(payload), both = b64d(opening);
  const key = await crypto.subtle.importKey("raw", both.slice(0, 32), { name: "AES-GCM" }, false, ["decrypt"]);
  return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: ct.slice(0, 12), additionalData: AAD }, key, ct.slice(12)));
}

describe("sealed packages", () => {
  it("have the same size for a short and a longer prediction, and never the same bytes", () => {
    const a = pack({ text: "yes", file: null }), b = pack({ text: "no, it falls by 30% within four weeks".repeat(20), file: null });
    expect(a.length).toBe(4096);
    expect(b.length).toBe(4096);
    expect(pack({ text: "yes", file: null })).not.toEqual(a);
    expect(unpack(a)).toEqual({ text: "yes", file: null });
  });
  it("pads by bytes, not characters, and carries the largest allowed file under the request limit", async () => {
    expect(pack({ text: "é日".repeat(300), file: null }).length).toBe(4096);
    const file = await readFileForPackage(new File([new Uint8Array(MAX_FILE)], "data.csv", { type: "text/csv" }));
    const p = pack({ text: "x".repeat(20_000), file });
    expect(Math.ceil(p.length / 3) * 4).toBeLessThan(1_000_000);
    expect(unpack(p).file!.name).toBe("data.csv");
    await expect(readFileForPackage(new File([new Uint8Array(MAX_FILE + 1)], "big"))).rejects.toThrow(/480 kB/);
  });
  it("shows contents from another program as text or as a file, and never trusts a file's name or type", () => {
    expect(unpack(new TextEncoder().encode("plain words"))).toEqual({ text: "plain words", file: null });
    expect(unpack(new Uint8Array([0xff, 0xfe, 0x00])).file!.name).toBe("contents.bin");
    const f = fileBlob({ name: "../..\\evil\u202egpj.html", type: "text/html", b64: btoa("<script>") });
    expect(f.blob.type).toBe("application/octet-stream");
    expect(f.name).not.toMatch(/[/\\\u202e]/);
  });
});

describe("a prediction only the team can open", () => {
  it("opens with its key, matches its commitment, and says nothing readable before that", async () => {
    const plain = pack({ text: "At least 90% is left", file: null });
    const { body, openingKey } = await sealForTeam(plain);
    expect(atob(body.payload_b64)).not.toContain("90%");
    const back = await open(body.payload_b64, openingKey);
    expect([...back]).toEqual([...plain]);
    expect(await commitment(back, b64d(openingKey).slice(32))).toBe(body.commitment);
    expect((await sealForTeam(plain)).body.commitment).not.toBe(body.commitment);
  });
  it("the shared vector (also opened by the API's own code in services/tests/blindvalidation) still opens", async () => {
    expect(unpack(await open(vector.payload_b64, vector.key_b64)).text).toBe(vector.text);
  });
  it("keeps earlier keys on the device, and reads its key file back for the right study only", async () => {
    const one = (await sealForTeam(pack({ text: "a", file: null }))).openingKey, two = (await sealForTeam(pack({ text: "b", file: null }))).openingKey;
    await saveKey("s1", one);
    await saveKey("s1", two);
    expect(await savedKeys("s1")).toEqual([two, one]);
    expect(await savedKeys("s2")).toEqual([]);
    const text = await keyFile({ id: "s1", title: "Bloom" }, two).text();
    expect(readKeyFile(text, "s1")).toBe(two);
    expect(() => readKeyFile(text, "s2")).toThrow(/another study: Bloom/);
    expect(() => readKeyFile("{}", "s1")).toThrow(/not an Agora key file/);
    expect(isKey("AAAA")).toBe(false);
  });
});
