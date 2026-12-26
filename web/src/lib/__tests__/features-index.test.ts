import { writeFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { FEATURES } from "@/lib/features";
import { FEATURE_INDEX } from "@/lib/features-index";

// The shell (navigation, route guard) reads this small index; the full registry of every tool's forms and lists stays
// out of the first load. After adding or renaming a tool: UPDATE_FEATURE_INDEX=1 npx vitest run features-index
const want = FEATURES.map((f) => ({ slug: f.slug, label: f.label, group: f.group, module: f.module, description: f.description,
  ...(f.flagged ? { flagged: true } : {}) }));

describe("features index", () => {
  it("matches the feature registry", () => {
    if (process.env.UPDATE_FEATURE_INDEX) {
      const rows = want.map((r) => `  ${JSON.stringify(r)},`).join("\n");
      writeFileSync(path.resolve(import.meta.dirname, "../features-index.ts"), `// Generated from lib/features.ts (see __tests__/features-index.test.ts). Do not edit by hand.
import type { NavGroup } from "./features";

export interface FeatureEntry { slug: string; label: string; group: NavGroup; module: string; description: string; flagged?: boolean }

export const NAV_GROUPS: NavGroup[] = ["Discover", "Groups", "Research tools", "Trust and deals", "AI", "Publishing", "Settings"];

export const FEATURE_INDEX: FeatureEntry[] = [
${rows}
];
`);
      return;
    }
    expect(FEATURE_INDEX).toEqual(want);
  });
});
