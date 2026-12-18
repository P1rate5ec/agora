import { describe, expect, it } from "vitest";

import { parseMinAge } from "../config";

describe("parseMinAge", () => {
  it("reads only 13 and 18; every other value is 18", () => {
    expect(parseMinAge("13")).toBe(13);
    expect(parseMinAge(" 13 ")).toBe(13);
    expect(parseMinAge("18")).toBe(18);
    expect(parseMinAge(undefined)).toBe(18);
    for (const v of ["", "14", "15", "16", "17", "12", "19", "13.0", "013", "thirteen"]) {
      expect(parseMinAge(v)).toBe(18);
    }
  });
});
