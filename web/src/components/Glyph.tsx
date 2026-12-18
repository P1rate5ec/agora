import { GLYPHS, GLYPH_PATHS, type GlyphName } from "@/lib/glyphs";

export type GlyphSize = "sm" | "md" | "lg" | "xl";

function Shapes({ k }: { k: GlyphName }) {
  return (
    <>
      {GLYPH_PATHS[k].map((s, i) => (
        <path key={i} d={s.d} fillRule={s.evenOdd ? "evenodd" : undefined} />
      ))}
    </>
  );
}

/**
 * An Agora icon: one Material icon (rounded) set in the surrounding text colour, sized like the text (1em; the size
 * classes set the font size). Decorative by default (aria-hidden). Pass `label` when the icon carries meaning on its
 * own: it becomes visually hidden text for screen readers and a hover title. Icons accompany words; they never
 * replace a text button.
 */
export function Glyph({ k, size = "md", label, className }: { k: GlyphName; size?: GlyphSize; label?: string; className?: string }) {
  const cls = `glyph glyph-${size}${className ? ` ${className}` : ""}`;
  if (!label) {
    return (
      <svg className={cls} viewBox="0 0 24 24" aria-hidden="true" focusable="false" data-glyph={k} data-icon={GLYPHS[k].icon}>
        <Shapes k={k} />
      </svg>
    );
  }
  return (
    <span className={cls} title={label} data-glyph={k} data-icon={GLYPHS[k].icon}>
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><Shapes k={k} /></svg>
      <span className="sr-only">{label}</span>
    </span>
  );
}
