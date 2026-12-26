import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const read = (p: string) => readFileSync(path.resolve(import.meta.dirname, p), "utf8");
const css = read("../../app/globals.css");
const tokens = JSON.parse(read("../../../../infra/branding/tokens.json"));

/** The colour variables of one theme block in globals.css. */
function theme(selector: string): Record<string, string> {
  const at = css.indexOf(selector);
  expect(at, selector).toBeGreaterThan(-1);
  return Object.fromEntries([...css.slice(at, css.indexOf("}", at)).matchAll(/--([\w-]+): (#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]));
}
const lum = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
};
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x! + 0.05) / (y! + 0.05); };

const THEMES = { dusk: ':root[data-theme="dark"], :root[data-theme="dusk"] {', light: ':root[data-theme="light"] {', sumi: ':root[data-theme="sumi"] {' };

describe("quiet text stays readable", () => {
  // Above WCAG AA (4.5): whole sentences are set in this colour, in a thin monospaced face.
  it.each(Object.entries(THEMES))("%s: at least 6:1 on every surface", (_name, selector) => {
    const c = theme(selector);
    for (const bg of ["bg", "surface", "surface-2"]) expect(ratio(c.muted!, c[bg]!), bg).toBeGreaterThanOrEqual(6);
    // Still quieter than the text it sits beside.
    expect(ratio(c.text!, c.bg!)).toBeGreaterThan(ratio(c.muted!, c.bg!));
  });

  it("the default theme, the chosen theme and the shared tokens agree", () => {
    expect(theme(":root {\n  --bg").muted).toBe(theme(THEMES.dusk).muted);
    expect(theme(THEMES.dusk).muted).toBe(tokens.dark.muted);
    expect(theme(THEMES.light).muted).toBe(tokens.light.muted);
  });
});
