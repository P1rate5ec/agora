// Plain words for rulebook templates and settings, and the differences between two versions.
import type { Params, TemplateKey, Version } from "./api";

export const TEMPLATES: Record<TemplateKey, { name: string; explain: string }> = {
  equal: { name: "Equal shares", explain: "Every person in the group gets the same share, whatever they did." },
  by_contribution: { name: "By contribution", explain: "Shares follow the work logged in the contribution ledger for the project. With nothing logged, shares are equal." },
  lab_owned: { name: "The lab holds it", explain: "Your lab or institution holds the whole share. The people who did the work are named and asked to confirm." },
  funder_first: { name: "Funder or employer first", explain: "A funder or employer takes a fixed share. The rest follows the logged work." },
};

export const KINDS: Record<string, string> = {
  idea: "Ideas", data: "Data", code: "Code", writing: "Writing", analysis: "Analysis", review: "Review",
  funding: "Funding", supervision: "Supervision", other: "Other",
};

export const STATUS: Record<Version["status"], string> = {
  proposed: "Being voted on", active: "In force", superseded: "Replaced", rejected: "Not passed", withdrawn: "Withdrawn",
  outdated: "Out of date", not_applied: "Not applied",
};

export const percent = (bps: number) => `${Number((bps / 100).toFixed(2))}%`;

const weightsText = (w: Params["kind_weights"]) => {
  const changed = Object.entries(w ?? {}).filter(([, v]) => v !== 1);
  return changed.length ? changed.map(([k, v]) => `${KINDS[k] ?? k} counts ${v}×`).join(", ") : "Every kind counts once";
};

/** A version's settings as labelled sentences. */
export function describe(template: TemplateKey, p: Params): [string, string][] {
  const out: [string, string][] = [["Split", TEMPLATES[template].name]];
  if (template === "lab_owned") out.push(["Held by", p.lab_name ?? ""]);
  if (template === "funder_first") out.push(["Funder or employer", p.funder_name ?? ""], ["Their share", percent(p.funder_bps ?? 0)]);
  if (template === "by_contribution" || template === "funder_first") out.push(["Kinds of work", weightsText(p.kind_weights)]);
  out.push(
    ["Time to object", `${p.objection_days ?? 14} day${(p.objection_days ?? 14) === 1 ? "" : "s"} after a title is registered`],
    ["When someone leaves", p.exit_rule === "existing_only" ? "They keep what they have and get nothing on new things" : "They keep what they have, and their logged work still counts"],
    ["Note to members", p.notice || "None"],
  );
  return out;
}

export function differences(a: Version, b: Version): { label: string; before: string; after: string }[] {
  const x = new Map(describe(a.template, a.params));
  const y = new Map(describe(b.template, b.params));
  return [...new Set([...x.keys(), ...y.keys()])]
    .filter((k) => x.get(k) !== y.get(k))
    .map((label) => ({ label, before: x.get(label) ?? "Not used", after: y.get(label) ?? "Not used" }));
}
