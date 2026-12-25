import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { Normaliser, type Vocabulary } from "../normalise";
import { build, ownCopy, scramble, type AnomalyFacts, type Signature } from "../signature";

const services = join(__dirname, "../../../../../services");
const json = <T,>(path: string) => JSON.parse(readFileSync(join(services, path), "utf-8")) as T;
const nz = new Normaliser(json<Vocabulary>("agora/modules/anomaly/data/vocab.json"));
const rows = json<{ entry: Partial<AnomalyFacts>; signature: Signature }[]>("tests/anomaly/fixtures/signatures.json");
const CHOICES: Record<string, string> = { higher: "up", lower: "down" };

const full = (e: Partial<AnomalyFacts>): AnomalyFacts => {
  const d = { system: "", method: "", quantity: "", other_names: "", conditions: "", expected: "", observed: "", magnitude: "", direction: "other", ...e };
  return { ...d, direction: CHOICES[d.direction] ?? d.direction };
};
const rounded = (s: Signature) => JSON.parse(JSON.stringify(s, (_k, v: unknown) => (typeof v === "number" ? Number(v.toPrecision(9)) : v))) as Signature;

describe("anomaly signature", () => {
  it("has a fixture to compare with", () => expect(rows.length).toBeGreaterThan(20));

  it.each(rows.map((r, i) => [i, r] as const))("matches the server's signature, entry %i", async (_i, r) => {
    expect(rounded(await scramble(build(nz, full(r.entry))))).toEqual(rounded(r.signature));
  });

  it("sends no readable word", async () => {
    const s = await scramble(build(nz, full({ system: "zebrafish embryos", quantity: "heart rate", observed: "beats stopped overnight" })));
    expect(JSON.stringify(s)).not.toMatch(/zebrafish|heart|beat/);
  });

  it("gives two copies of the same text different fingerprints", async () => {
    const facts = { ...full({ system: "yeast" }), label: "a", free_text: "" };
    const [a, b] = [await ownCopy(facts), await ownCopy(facts)];
    expect(a.sha256).not.toBe(b.sha256);
    expect(a.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(JSON.parse(a.text).entry.system).toBe("yeast");
  });
});
