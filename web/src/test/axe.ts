import axe from "axe-core";

/** Ids of the accessibility rules `el` breaks (colour contrast needs a real browser: the smoke walk covers it). */
export async function axeViolations(el: Element): Promise<string[]> {
  const r = await axe.run(el, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
  return r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ").slice(0, 200)}`);
}
