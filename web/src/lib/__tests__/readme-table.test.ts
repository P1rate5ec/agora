// web/README.md lists every feature. The table is only worth reading while it is true, so it is checked.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { FEATURES } from "@/lib/features";

const APP = join(process.cwd(), "src/app/(app)");
const readme = readFileSync(join(process.cwd(), "README.md"), "utf8");

it("the README's feature table matches the registry and the page folders", () => {
  const table = readme.slice(readme.indexOf("| Feature | Group | Pages |")).split("\n\n")[0]!.split("\n").slice(2)
    .map((l) => l.split("|").slice(1, -1).map((c) => c.trim()));
  const pages = (slug: string) => {
    const dir = join(APP, slug);
    if (!existsSync(dir)) return `\`/${slug}\``;
    const found = (readdirSync(dir, { recursive: true }) as string[]).map((f) => f.replace(/\\/g, "/")).filter((f) => /(^|\/)page\.tsx$/.test(f));
    return found.map((f) => `/${slug}/${f}`.replace(/\/page\.tsx$/, "")).sort().map((p) => `\`${p}\``).join(", ");
  };
  expect(table.map((r) => r.slice(0, 4))).toEqual(FEATURES.map((f) => [f.label, f.group, pages(f.slug), `\`${f.module}\``]));
  for (const [i, f] of FEATURES.entries()) {
    const how = table[i]![4]!;
    expect(how.startsWith(f.custom ? "own: " : "generic screen"), f.slug).toBe(true);
    expect(how.endsWith(", feature flag"), `${f.slug}: flag`).toBe(!!f.flagged);
    for (const [, dir] of how.matchAll(/`(components\/[^`]+)`/g)) expect(existsSync(join(process.cwd(), "src", dir!)), dir).toBe(true);
  }
});

it("a feature with its own page folder is marked custom, so the generic screen is not built for it too", () => {
  expect(FEATURES.filter((f) => existsSync(join(APP, f.slug, "page.tsx")) !== !!f.custom).map((f) => f.slug)).toEqual([]);
});
