"use client";
import { useState, type ReactNode } from "react";
import { VISIBILITY_LEVELS, type Visibility } from "@/lib/api/types";
import type { GlyphName } from "@/lib/glyphs";
import { BottomSheet } from "./kit";
import { Glyph } from "./Glyph";
import "@/styles/profile.css";

/** A kanji and a plain-language line for each level (shown on the control and in the explainer sheet). */
export const VISIBILITY_INFO: Record<Visibility, { glyph: GlyphName; text: string }> = {
  public: { glyph: "open", text: "Everyone who can open your profile." },
  followers: { glyph: "voice", text: "People who follow you, and your connections." },
  matches: { glyph: "bond", text: "Only your connections: people whose connect request you accepted, or who accepted yours." },
  private: { glyph: "shut", text: "Only you." },
};

/** Who-sees-this control for one profile field: the level's kanji, a native select (keyboard and screen-reader
 * friendly, and the phone's own picker) and an explainer sheet. `compact` hides the visible field name, for use
 * right under the field it controls; the select is then named "Who can see <label>". */
export function VisibilitySelect({ id, label, value, onChange, compact = false, disabled = false, sheetNote, levelText }: {
  id: string; label: string; value: Visibility; onChange: (v: Visibility) => void; compact?: boolean; disabled?: boolean;
  /** Extra line at the end of the explainer sheet (e.g. how a level applies to this item). */
  sheetNote?: ReactNode;
  /** Per-level wording that replaces the default line, where a level means something narrower for this item. */
  levelText?: Partial<Record<Visibility, string>>;
}) {
  const [help, setHelp] = useState(false);
  const info = VISIBILITY_INFO[value] ?? VISIBILITY_INFO.public;
  const textOf = (v: Visibility) => levelText?.[v] ?? VISIBILITY_INFO[v].text;
  return (
    <div className={`vis-row${compact ? " vis-compact" : ""}`}>
      {compact ? <span className="vis-cap" aria-hidden="true">Visible to</span> : <label htmlFor={id} className="vis-label">{label}</label>}
      <span className={`vis-pick vis-${value}`}>
        <Glyph k={info.glyph} size="sm" className="vis-glyph" />
        <select id={id} value={value} onChange={(e) => onChange(e.target.value as Visibility)} disabled={disabled}
          aria-label={compact ? `Who can see ${label}` : undefined} title={textOf(value)}>
          {VISIBILITY_LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
        </select>
      </span>
      <button type="button" className="vis-help" aria-label={`What the levels mean (${label})`} onClick={() => setHelp(true)}>?</button>
      <BottomSheet open={help} onClose={() => setHelp(false)} title="Who can see this" width={460}
        description="Pick a level for each part of your profile. You can change it at any time.">
        <ul className="vis-explain">
          {VISIBILITY_LEVELS.map((l) => (
            <li key={l.value} aria-current={l.value === value ? "true" : undefined}>
              <Glyph k={VISIBILITY_INFO[l.value].glyph} size="md" />
              <span><strong>{l.label}</strong><span className="small muted">{textOf(l.value)}</span></span>
            </li>
          ))}
        </ul>
        {sheetNote && <p className="small muted vis-note">{sheetNote}</p>}
      </BottomSheet>
    </div>
  );
}
