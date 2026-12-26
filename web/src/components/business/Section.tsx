import type { ReactNode } from "react";
import type { GlyphName } from "@/lib/glyphs";
import { SectionHeading } from "@/components/kit";
import s from "./business.module.css";

/** A titled part of a business page, with the same heading as everywhere else in Agora. */
export function Section({ glyph, title, lede, id, children }: { glyph: GlyphName; title: string; lede?: string; id?: string; children: ReactNode }) {
  const hid = id ? `${id}-title` : undefined;
  return (
    <section className={s.section} aria-labelledby={hid} id={id}>
      <SectionHeading glyph={glyph} id={hid}>{title}</SectionHeading>
      {lede && <p className={s.sectionLede}>{lede}</p>}
      {children}
    </section>
  );
}
