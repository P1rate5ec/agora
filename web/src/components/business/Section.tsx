import type { ReactNode } from "react";
import type { GlyphName } from "@/lib/glyphs";
import { Glyph } from "../Glyph";
import s from "./business.module.css";

/** A numbered section with an icon mark, ryoku-style. The icon is decorative; the heading carries the meaning. */
export function Section({ num, glyph, title, lede, id, children }: { num: string; glyph: GlyphName; title: string; lede?: string; id?: string; children: ReactNode }) {
  const hid = id ? `${id}-title` : undefined;
  return (
    <section className={s.section} aria-labelledby={hid} id={id}>
      <div className={s.sectionMark} aria-hidden="true">
        <Glyph k={glyph} className={s.icon} />
        <span className={s.num}>{num}</span>
        <span className={s.rule} />
      </div>
      <div>
        <h2 className={s.sectionTitle} id={hid}>{title}</h2>
        {lede && <p className={s.sectionLede}>{lede}</p>}
        {children}
      </div>
    </section>
  );
}
