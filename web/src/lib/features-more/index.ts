/**
 * Per-item flows for the feature registry (src/lib/features.ts): what happens after "Open" on a manuscript, a
 * workspace, an exam, a study and so on. Kept apart from the base registry so each file stays readable.
 *
 * An extension adds to one feature (by slug): `sections` are appended; `patch` adds a detail view, item actions or a
 * hint to an existing section (by its title). Paths follow each module's router.py; every form body is checked
 * against the API schema by src/lib/__tests__/contract.test.ts.
 */
import type { Feature, ItemAction, Section } from "../features";

export interface SectionPatch {
  detail?: Section[];
  /** Added after the section's own actions. */
  actions?: ItemAction[];
  hint?: string;
  /** A create form for a list that had none. */
  create?: Section["create"];
  /** Keep the answer of the section's own create form on screen (it carries the new item's id). */
  showCreate?: boolean;
  /** Extra columns under each item's title. */
  metaKeys?: string[];
}
export interface Extension {
  patch?: Record<string, SectionPatch>;
  sections?: Section[];
  notices?: string[];
}

import { PUBLISHING } from "./publishing";
import { WORKSPACES } from "./workspaces";
import { AI_TEAMS } from "./ai-teams";
import { ESCROW_DEAL, TRUST } from "./trust";
import { RESEARCH } from "./research";
import { MORE } from "./more";

export const EXTENSIONS: Record<string, Extension> = {
  ...PUBLISHING,
  ...WORKSPACES,
  ...AI_TEAMS,
  ...TRUST,
  ...RESEARCH,
  ...MORE,
};

/** Sections shown on hand-built item pages (not part of a registry feature): name -> sections, `{pid}` = the item. */
export const ITEM_PAGES: Record<string, Section[]> = { "escrow-deal": ESCROW_DEAL };

export function extendFeatures(base: Feature[]): Feature[] {
  return base.map((f) => {
    const x = EXTENSIONS[f.slug];
    if (!x) return f;
    const sections = f.sections.map((s) => {
      const p = x.patch?.[s.title];
      if (!p) return s;
      return { ...s, ...(p.hint ? { hint: p.hint } : {}), ...(p.create && !s.create ? { create: p.create } : {}),
        ...(p.showCreate && s.create ? { create: { ...s.create, show: true } } : {}),
        ...(p.metaKeys ? { metaKeys: [...new Set([...(s.metaKeys ?? []), ...p.metaKeys])] } : {}), ...(p.detail ? { detail: [...(s.detail ?? []), ...p.detail] } : {}),
        ...(p.actions ? { actions: [...(s.actions ?? []), ...p.actions] } : {}) };
    });
    return { ...f, notices: [...(f.notices ?? []), ...(x.notices ?? [])], sections: [...sections, ...(x.sections ?? [])] };
  });
}

/** Extensions that name a feature or section the registry does not have (a typo would silently do nothing). */
export function unmatchedExtensions(base: Feature[]): string[] {
  const out: string[] = [];
  for (const [slug, x] of Object.entries(EXTENSIONS)) {
    const f = base.find((b) => b.slug === slug);
    if (!f) { out.push(slug); continue; }
    for (const title of Object.keys(x.patch ?? {})) if (!f.sections.some((s) => s.title === title)) out.push(`${slug} / ${title}`);
  }
  return out;
}
