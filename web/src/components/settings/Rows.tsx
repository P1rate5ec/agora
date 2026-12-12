"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import type { GlyphName } from "@/lib/glyphs";
import { Glyph } from "../Glyph";

/** One settings row (M10, M11, M69, M70, M72): 56px+, optional kanji, a title, a one-line summary, an optional value at
 * the end and a chevron. A link (`href`) moves to another screen; a button (`onClick`) opens a sheet. */
export function SettingsRow({ href, onClick, glyph, title, summary, value, danger = false, expanded, label }: {
  href?: string; onClick?: () => void; glyph?: GlyphName; title: ReactNode; summary?: ReactNode; value?: ReactNode;
  danger?: boolean; expanded?: boolean; label?: string;
}) {
  const cls = `st-row press${danger ? " is-danger" : ""}`;
  const inner = (
    <>
      {glyph && <Glyph k={glyph} className="st-row-glyph" />}
      <span className="st-row-text">
        <span className="st-row-title">{title}</span>
        {summary && <span className="st-row-sum">{summary}</span>}
      </span>
      {value !== undefined && value !== null && <span className="st-row-value">{value}</span>}
      <span className="st-row-chev" aria-hidden="true">›</span>
    </>
  );
  if (href) return <Link href={href} className={cls} aria-label={label}>{inner}</Link>;
  return (
    <button type="button" className={cls} onClick={onClick} aria-label={label} aria-haspopup="dialog" aria-expanded={expanded}>
      {inner}
    </button>
  );
}

/** A card of rows separated by hairlines. */
export function RowList({ children, label }: { children: ReactNode; label?: string }) {
  return <div className="card st-rows" role={label ? "group" : undefined} aria-label={label}>{children}</div>;
}
