"use client";
import { Select } from "@/components/kit/Select";
import { useState } from "react";
import { CATEGORY_LABEL, STAGE_LABEL, type Category, type OrgIn } from "@/lib/api/business";
import s from "./business.module.css";

export interface OrgDraft {
  name: string; tagline: string; about: string; website: string; location: string; fields: string; stage: string;
  team_size: string; looking_for: Category[];
}
export const emptyOrg: OrgDraft = { name: "", tagline: "", about: "", website: "", location: "", fields: "", stage: "idea", team_size: "1", looking_for: [] };

export function orgBody(d: OrgDraft): Omit<OrgIn, "kind"> {
  return {
    name: d.name.trim(), tagline: d.tagline, about: d.about, website: d.website.trim(), location: d.location, stage: d.stage,
    team_size: Math.max(1, Math.round(Number(d.team_size) || 1)), looking_for: d.looking_for,
    fields: d.fields.split(",").map((f) => f.trim()).filter(Boolean).slice(0, 12),
  };
}

export function useOrgDraft(initial: OrgDraft = emptyOrg) {
  const [d, setD] = useState<OrgDraft>(initial);
  const set = <K extends keyof OrgDraft>(k: K, v: OrgDraft[K]) => setD((x) => ({ ...x, [k]: v }));
  return { d, set, reset: () => setD(initial) };
}

/** The fields of an organisation page, for creating and editing. */
export function OrgFields({ d, set, idPrefix = "org" }: { d: OrgDraft; set: ReturnType<typeof useOrgDraft>["set"]; idPrefix?: string }) {
  const id = (k: string) => `${idPrefix}-${k}`;
  return (
    <>
      <div className={s.filters}>
        <div className="field"><label htmlFor={id("name")}>Name</label>
          <input id={id("name")} type="text" required minLength={2} maxLength={120} value={d.name} onChange={(e) => set("name", e.target.value)} /></div>
        <div className="field"><label htmlFor={id("stage")}>Stage</label>
          <Select id={id("stage")} value={d.stage} onChange={(v) => set("stage", v)} options={Object.entries(STAGE_LABEL).map(([k, v]) => ({ value: k, label: v }))} /></div>
        <div className="field"><label htmlFor={id("size")}>Team size</label>
          <input id={id("size")} type="number" min={1} max={1000000} value={d.team_size} onChange={(e) => set("team_size", e.target.value)} /></div>
      </div>
      <div className="field"><label htmlFor={id("tagline")}>One line about you</label>
        <input id={id("tagline")} type="text" maxLength={200} value={d.tagline} onChange={(e) => set("tagline", e.target.value)} /></div>
      <div className="field"><label htmlFor={id("about")}>About (optional)</label>
        <textarea id={id("about")} rows={3} maxLength={5000} value={d.about} onChange={(e) => set("about", e.target.value)} /></div>
      <div className={s.filters}>
        <div className="field"><label htmlFor={id("web")}>Website (optional)</label>
          <input id={id("web")} type="text" inputMode="url" maxLength={300} placeholder="https://example.org" value={d.website} onChange={(e) => set("website", e.target.value)} /></div>
        <div className="field"><label htmlFor={id("loc")}>Location (optional)</label>
          <input id={id("loc")} type="text" maxLength={120} value={d.location} onChange={(e) => set("location", e.target.value)} /></div>
      </div>
      <div className="field"><label htmlFor={id("fields")}>Fields (comma separated)</label>
        <input id={id("fields")} type="text" value={d.fields} onChange={(e) => set("fields", e.target.value)} placeholder="Ecology, Machine learning" /></div>
      <fieldset><legend>Looking for</legend>
        <div className={s.chips}>
          {(Object.keys(CATEGORY_LABEL) as Category[]).map((c) => (
            <label key={c} className={s.chip}><input type="checkbox" checked={d.looking_for.includes(c)}
              onChange={() => set("looking_for", d.looking_for.includes(c) ? d.looking_for.filter((y) => y !== c) : [...d.looking_for, c])} />{CATEGORY_LABEL[c]}</label>
          ))}
        </div></fieldset>
    </>
  );
}
