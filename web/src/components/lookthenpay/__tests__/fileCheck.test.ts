// The browser's own test of a file must answer like the server's fixed script. Both read the same cases:
// services/tests/lookthenpay/claim_cases.json (checked there by test_claims.py).
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import type { Claim } from "@/lib/api/lookthenpay";
import { describeClaim } from "../claims";
import { keeps, lookAt, suggest } from "../fileCheck";
import { readParams } from "../ClaimBuilder";
import { parseMoney, money } from "@/components/deals/parts";

const cases = JSON.parse(readFileSync(path.resolve(process.cwd(), "../services/tests/lookthenpay/claim_cases.json"), "utf8")) as {
  claims: (Claim & { text: string })[]; files: { name: string; content: string; kept: Record<string, boolean> }[];
};
const bytes = (s: string) => new TextEncoder().encode(s);

describe("claims in the browser", () => {
  it.each(cases.claims)("says $text like the server", (c) => { expect(describeClaim(c)).toBe(c.text); });
  it.each(cases.files)("tests the file $name like the server", (f) => {
    const look = lookAt(bytes(f.content));
    expect(Object.fromEntries(cases.claims.map((c) => [c.id, keeps(c, look, "")]))).toEqual(f.kept);
  });
  it("knows a file by its first bytes and never throws on rubbish", () => {
    expect(lookAt(new Uint8Array([0x50, 0x4b, 3, 4, 0])).format).toBe("zip");
    expect(lookAt(new Uint8Array([0xff, 0xfe, 0x80, 0x81])).format).toBeNull();
    expect(lookAt(bytes("a,b\n\0,1\n")).format).toBeNull();
  });
  it("suggests only what is true for the file", () => {
    for (const f of cases.files) {
      const look = lookAt(bytes(f.content));
      for (const s of suggest(look)) expect(keeps({ id: "x", ...s }, look, ""), `${f.name}: ${describeClaim(s)}`).toBe(true);
    }
  });
});

describe("what a seller types", () => {
  it("turns settings into claim params or says what is missing", () => {
    expect(readParams("row_count_at_least", ["min"], { min: "1,200" }, [])).toEqual({ min: 1200 });
    expect(readParams("row_count_at_least", ["min"], { min: "1.5" }, [])).toMatch(/whole number/);
    expect(readParams("column_range", ["column", "min?", "max?"], { column: "age" }, [])).toMatch(/lowest/);
    expect(readParams("column_range", ["column", "min?", "max?"], { column: "age", min: "9", max: "1" }, [])).toMatch(/above/);
    expect(readParams("columns_include", ["columns"], { columns: "id, dx, id" }, [])).toEqual({ columns: ["id", "dx"] });
    expect(readParams("allowed_values", ["column", "values"], { column: "dx", values: "a\nb\n\na" }, [])).toEqual({ column: "dx", values: ["a", "b"] });
  });
  it("reads money exactly", () => {
    expect([parseMoney("250"), parseMoney("0.1"), parseMoney("1,250.50"), parseMoney("12,50"), parseMoney("1 000")]).toEqual([25000, 10, 125050, 1250, 100000]);
    expect([parseMoney("1.234"), parseMoney("-5"), parseMoney("abc"), parseMoney("")]).toEqual([null, null, null, null]);
    expect(money(125050, "EUR")).toBe("1,250.50\u00a0EUR");
  });
});
