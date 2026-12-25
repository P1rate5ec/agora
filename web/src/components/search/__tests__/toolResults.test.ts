import { describe, expect, it } from "vitest";
import type { FeatureSet } from "@/lib/release";
import { findTools } from "../ToolResults";

const set = (...mods: string[]): FeatureSet => ({ modules: Object.fromEntries(mods.map((m) => [m, "ga"])), staff: false });

describe("tools in search", () => {
  it("finds a tool by its name once its module is on, and never while it is off", () => {
    expect(findTools("cold read", set("coldread")).map((t) => t.href)).toEqual(["/cold-read"]);
    expect(findTools("cold read", set("feed", "governance"))).toEqual([]);
    expect(findTools("cold read", undefined)).toEqual([]);
  });

  it("finds destinations that live in the main navigation, and puts names before descriptions", () => {
    expect(findTools("surveys", set("surveys")).map((t) => t.href)).toEqual(["/surveys"]);
    expect(findTools("folklore", set("folklore", "coldread"))[0]?.href).toBe("/folklore");
    expect(findTools("ab", set("vault"))).toEqual([]);
  });
});
