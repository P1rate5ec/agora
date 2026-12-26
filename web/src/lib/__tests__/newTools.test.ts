import { describe, expect, it } from "vitest";
import { ANNOUNCED, benefitOf, NEW_DAYS, newTools, remember } from "../newTools";
import { TOOL_INTROS, toolHelp, toolRoot } from "../toolIntros";
import { findArticle } from "@/content/help";
import type { Channel, FeatureSet } from "../api/features";

const set = (modules: Record<string, Channel>): FeatureSet => ({ modules, staff: false });
const DAY = 86_400_000;
const slugs = (l: { slug: string }[]) => l.map((t) => t.slug);

describe("what counts as a new tool", () => {
  const start = remember(null, set({ governance: "core", seal: "ga" }), 1);
  it("nothing is new to someone who has just joined", () => {
    expect(newTools(start, set({ governance: "core", seal: "ga" }), 2)).toEqual([]);
  });
  it("a tool switched on later is new, until it is opened or two weeks have passed", () => {
    const now = set({ governance: "core", seal: "ga", vault: "ga" });
    const m = remember(start, now, DAY);
    expect(slugs(newTools(m, now, DAY + 1))).toEqual(["vault"]);
    expect(newTools({ ...m, opened: ["vault"] }, now, DAY + 1)).toEqual([]);
    expect(newTools(m, now, DAY + NEW_DAYS * DAY)).toEqual([]);
  });
  it("a tool that is off is never named, and one that comes back is not announced twice", () => {
    const m = remember(start, set({ governance: "core", seal: "ga", vault: "ga" }), DAY);
    expect(newTools(m, set({ governance: "core" }), DAY + 1)).toEqual([]);
    const back = remember(m, set({ governance: "core", vault: "ga" }), 40 * DAY);
    expect(newTools(back, set({ governance: "core", vault: "ga" }), 40 * DAY)).toEqual([]);
  });
  it("closing a first-visit card before the first look does not make everything new", () => {
    const m = remember({ first: {}, opened: [], told: [], met: ["seals"] }, set({ seal: "ga" }), DAY);
    expect(newTools(m, set({ seal: "ga" }), DAY)).toEqual([]);
    expect(m.met).toEqual(["seals"]);
  });
  it("launch modules are not tools to announce", () => {
    const m = remember(start, set({ governance: "core", seal: "ga", questions: "core" }), DAY);
    expect(newTools(m, set({ governance: "core", questions: "core" }), DAY)).toEqual([]);
  });
});

describe("first-visit words", () => {
  it("every tool has them, short and without jargon", () => {
    for (const t of ANNOUNCED) {
      const i = TOOL_INTROS[t.slug];
      expect(i, t.slug).toBeDefined();
      expect(i!.what.length, t.slug).toBeLessThanOrEqual(150);
      expect(i!.when.length, t.slug).toBeLessThanOrEqual(150);
      expect(`${i!.what} ${i!.when}`, t.slug).not.toMatch(/\b(hash|JSON|manifest|payload|metadata|API|SHA)\b/i);
      expect(benefitOf(t.slug), t.slug).toMatch(/[.?!]$/);
    }
  });
  it("belong to a tool's front page only", () => {
    expect(toolRoot("/seals")).toBe("seals");
    expect(toolRoot("/seals/abc")).toBeNull();
    expect(toolRoot("/constructor")).toBeNull();
  });
});

it("the help link of a tool opens an article about that tool, which is there while the tool is on", () => {
  for (const t of ANNOUNCED) {
    const link = toolHelp(t.slug);
    if (link) expect(findArticle(link.replace("/help/", ""))?.module, t.slug).toBe(t.module);
  }
  expect(ANNOUNCED.filter((t) => !toolHelp(t.slug)).map((t) => t.slug)).toEqual(["governance", "dead-ends"]);
});
