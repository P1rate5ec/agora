"use client";
import type { ReactNode } from "react";
import type { GlyphName } from "@/lib/glyphs";
import { Glyph } from "../Glyph";

/** Content width (S10). `feed` = a 640px column (lists, feeds, threads, profiles), with `rail` a 300px side column on
 * wide screens (below 1100px the rail drops under the column); `form` = 720px (settings, editors, forms); `wide` =
 * 1100px (galleries, tools). The app shell already applies the route's width to every (app) page (lib/layout.ts);
 * use Page inside a screen only to add a rail or override. */
export function Page({ width = "feed", rail, children, className }: {
  width?: "feed" | "form" | "wide"; rail?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <div className={`kit-page kit-page-${width}${rail ? " has-rail" : ""}${className ? ` ${className}` : ""}`}>
      <div className="kit-page-main">{children}</div>
      {rail && <aside className="kit-page-rail">{rail}</aside>}
    </div>
  );
}

/** Section heading (S3): an 11px uppercase tracked label with its icon, e.g. "[explore] SUGGESTIONS". One style for every
 * section inside a page. `action` sits at the right end (a "See all ›" link or a small button). */
export function SectionHeading({ children, glyph, as: H = "h2", action, id, className }: {
  children: ReactNode; glyph?: GlyphName; as?: "h2" | "h3" | "h4"; action?: ReactNode; id?: string; className?: string;
}) {
  return (
    <div className={`kit-section-head${className ? ` ${className}` : ""}`}>
      <H id={id} className="kit-section-h">{glyph && <Glyph k={glyph} size="sm" />}<span>{children}</span></H>
      {action && <div className="kit-section-action">{action}</div>}
    </div>
  );
}

/** Card title (S3): sentence case, 20px (17px on phones), at most one per card. */
export function CardTitle({ children, as: H = "h3", className, id }: { children: ReactNode; as?: "h2" | "h3" | "h4"; className?: string; id?: string }) {
  return <H id={id} className={`kit-card-title${className ? ` ${className}` : ""}`}>{children}</H>;
}
